// AWS Cost Optimizer Dashboard - frontend logic

const API_URL = window.API_URL || 'http://localhost:3000';
let timeseriesChart = null;
let serviceChart = null;

// ---------- API helpers ----------

async function api(path, options = {}) {
  const url = `${API_URL}${path}`;
  const resp = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!resp.ok) {
    throw new Error(`API ${resp.status}: ${await resp.text()}`);
  }
  return resp.json();
}

// ---------- formatting ----------

const fmtUsd = (n) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', maximumFractionDigits: 2,
}).format(n);

const fmtNum = (n) => new Intl.NumberFormat('en-US').format(n);

// ---------- data loaders ----------

async function loadAll(days) {
  const [summary, byService, timeseries, recs] = await Promise.all([
    api(`/costs/summary?days=${days}`),
    api(`/costs/by-service?days=${days}`),
    api(`/costs/timeseries?days=${days}`),
    api(`/recommendations/latest`).catch(() => ({ recommendations: [], summary: '' })),
  ]);

  renderSummary(summary, days);
  renderTimeseries(timeseries);
  renderServiceChart(byService);
  renderTopTable(byService);
  renderRecommendations(recs);
  updateLastUpdated();
}

// ---------- renderers ----------

function renderSummary(s, days) {
  document.getElementById('kpi-total').textContent = fmtUsd(s.total_usd);
  document.getElementById('kpi-period').textContent = `Last ${days} days`;
  document.getElementById('kpi-daily').textContent = fmtUsd(s.daily_avg_usd);
  document.getElementById('kpi-services').textContent = fmtNum(s.service_count);
  document.getElementById('kpi-points').textContent = fmtNum(s.data_points);
}

function renderTimeseries(data) {
  const ctx = document.getElementById('timeseries-chart').getContext('2d');
  const labels = data.series.map(p => p.date);
  const values = data.series.map(p => p.cost_usd);

  if (timeseriesChart) timeseriesChart.destroy();
  timeseriesChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label: 'Daily Cost (USD)',
        data: values,
        borderColor: '#2563eb',
        backgroundColor: 'rgba(37, 99, 235, 0.1)',
        fill: true,
        tension: 0.3,
        pointRadius: 2,
        pointHoverRadius: 5,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: {
          beginAtZero: true,
          ticks: { callback: v => fmtUsd(v) },
        },
      },
    },
  });
}

function renderServiceChart(data) {
  const ctx = document.getElementById('service-chart').getContext('2d');
  const top = data.services.slice(0, 8);
  const otherTotal = data.services.slice(8).reduce((sum, s) => sum + s.total_usd, 0);
  const labels = top.map(s => s.service.replace('Amazon ', '').replace('AWS ', ''));
  const values = top.map(s => s.total_usd);
  if (otherTotal > 0) {
    labels.push('Other');
    values.push(otherTotal);
  }

  const palette = [
    '#2563eb', '#7c3aed', '#16a34a', '#f59e0b',
    '#dc2626', '#0891b2', '#ec4899', '#84cc16', '#94a3b8',
  ];

  if (serviceChart) serviceChart.destroy();
  serviceChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels,
      datasets: [{ data: values, backgroundColor: palette, borderWidth: 2 }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: 'right', labels: { boxWidth: 12, font: { size: 11 } } },
        tooltip: {
          callbacks: { label: (c) => `${c.label}: ${fmtUsd(c.parsed)}` },
        },
      },
    },
  });
}

function renderTopTable(data) {
  const tbody = document.getElementById('top-tbody');
  const top10 = data.services.slice(0, 10);
  const maxCost = top10[0]?.total_usd || 1;

  if (top10.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="loading">No cost data yet — collector hasn't run.</td></tr>`;
    return;
  }

  tbody.innerHTML = top10.map((svc, i) => `
    <tr>
      <td>${i + 1}</td>
      <td><strong>${escapeHtml(svc.service)}</strong></td>
      <td>${fmtUsd(svc.total_usd)}</td>
      <td>${svc.pct_of_total}%</td>
      <td>
        <div class="bar" style="width: ${(svc.total_usd / maxCost) * 100}%"></div>
      </td>
    </tr>
  `).join('');
}

function renderRecommendations(data) {
  const summary = document.getElementById('ai-summary');
  const list = document.getElementById('recommendations-list');

  if (!data.recommendations || data.recommendations.length === 0) {
    summary.style.display = 'none';
    list.innerHTML = `<div class="loading">No recommendations yet. Click "Generate Fresh Recommendations" to invoke the GenAI advisor.</div>`;
    return;
  }

  summary.style.display = 'block';
  summary.textContent = data.summary || 'AI-generated cost optimization recommendations';

  list.innerHTML = data.recommendations.map(rec => `
    <div class="rec-item">
      <div class="rec-header">
        <div>
          <div class="rec-title">${escapeHtml(rec.title)}</div>
          <div class="rec-meta">
            <span class="tag tag-priority-${(rec.priority || 'medium').toLowerCase()}">${escapeHtml(rec.priority || 'MEDIUM')}</span>
            <span class="tag tag-service">${escapeHtml(rec.service || 'AWS')}</span>
            <span class="tag tag-effort">${escapeHtml(rec.effort || 'MEDIUM')} effort</span>
          </div>
        </div>
        <div class="savings-pill">~${fmtUsd(rec.estimated_monthly_savings_usd || 0)}/mo</div>
      </div>
      <div class="rec-rationale">${escapeHtml(rec.rationale || '')}</div>
      ${Array.isArray(rec.actions) && rec.actions.length ? `
        <ol class="rec-actions">
          ${rec.actions.map(a => `<li>${escapeHtml(a)}</li>`).join('')}
        </ol>
      ` : ''}
    </div>
  `).join('');
}

function updateLastUpdated() {
  const now = new Date();
  document.getElementById('last-updated').textContent =
    `Updated ${now.toLocaleTimeString()}`;
}

// ---------- helpers ----------

function escapeHtml(s) {
  if (s == null) return '';
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

// ---------- event handlers ----------

document.getElementById('refresh-btn').addEventListener('click', () => {
  const days = parseInt(document.getElementById('period-select').value, 10);
  loadAll(days).catch(err => alert(`Failed to load: ${err.message}`));
});

document.getElementById('period-select').addEventListener('change', (e) => {
  const days = parseInt(e.target.value, 10);
  loadAll(days).catch(err => alert(`Failed to load: ${err.message}`));
});

document.getElementById('refresh-recs-btn').addEventListener('click', async () => {
  const btn = document.getElementById('refresh-recs-btn');
  btn.disabled = true;
  btn.textContent = 'Generating…';
  try {
    await api('/recommendations/refresh', { method: 'POST' });
    setTimeout(async () => {
      const recs = await api('/recommendations/latest');
      renderRecommendations(recs);
      btn.disabled = false;
      btn.textContent = 'Generate Fresh Recommendations';
    }, 30000);
  } catch (err) {
    alert(`Refresh failed: ${err.message}`);
    btn.disabled = false;
    btn.textContent = 'Generate Fresh Recommendations';
  }
});

// ---------- bootstrap ----------

document.addEventListener('DOMContentLoaded', () => {
  const days = parseInt(document.getElementById('period-select').value, 10);
  loadAll(days).catch(err => {
    console.error(err);
    document.getElementById('top-tbody').innerHTML =
      `<tr><td colspan="5" class="loading">Failed to load: ${err.message}</td></tr>`;
  });
});

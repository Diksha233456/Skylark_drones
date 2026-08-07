/**
 * Skylark Drones BI Agent — Frontend JavaScript
 * Handles: Plotly chart rendering, Ask AI AJAX, tab switching, sidebar toggle.
 */

/* ── Plotly chart rendering ───────────────────────────────── */

/**
 * Render all elements with class `chart-container` that carry a `data-fig`
 * attribute containing a Plotly figure JSON string.
 */
function renderCharts() {
  document.querySelectorAll('.chart-container[data-fig]').forEach((el) => {
    const raw = el.getAttribute('data-fig');
    if (!raw) return;
    try {
      const fig = JSON.parse(raw);
      const data   = fig.data   || [];
      const layout = fig.layout || {};

      // Force transparent backgrounds for dark-mode integration
      layout.paper_bgcolor = 'rgba(0,0,0,0)';
      layout.plot_bgcolor  = 'rgba(0,0,0,0)';
      layout.font          = { family: 'Inter, sans-serif', color: '#94a3b8' };

      const config = {
        responsive: true,
        displayModeBar: false,
      };

      Plotly.react(el, data, layout, config);
    } catch (err) {
      console.warn('Chart render error:', err, 'Element:', el.id);
    }
  });
}

/* Run after Plotly CDN has loaded */
document.addEventListener('DOMContentLoaded', () => {
  // Plotly might still be loading — retry up to 3 times
  let attempts = 0;
  const tryRender = () => {
    if (typeof Plotly !== 'undefined') {
      renderCharts();
    } else if (attempts < 10) {
      attempts++;
      setTimeout(tryRender, 300);
    }
  };
  tryRender();

  // Sidebar mobile toggle
  const toggle   = document.getElementById('sidebarToggle');
  const sidebar  = document.getElementById('sidebar');
  if (toggle && sidebar) {
    toggle.addEventListener('click', () => sidebar.classList.toggle('open'));
    // Close sidebar when clicking outside on mobile
    document.addEventListener('click', (e) => {
      if (window.innerWidth <= 768 && !sidebar.contains(e.target) && e.target !== toggle) {
        sidebar.classList.remove('open');
      }
    });
  }
});

/* ── Ask AI ───────────────────────────────────────────────── */

/**
 * Set question text in the Ask AI input and optionally submit.
 * @param {string} text
 */
function setQuestion(text) {
  const input = document.getElementById('askInput');
  if (input) {
    input.value = text;
    input.focus();
  }
}

/**
 * Submit the question to /api/ask via AJAX and render the answer.
 */
async function submitQuestion() {
  const input  = document.getElementById('askInput');
  const btn    = document.getElementById('askBtn');
  const btnTxt = document.getElementById('askBtnText');
  const spinner = document.getElementById('askBtnSpinner');

  if (!input) return;
  const question = input.value.trim();
  if (!question) {
    input.focus();
    return;
  }

  // Loading state
  if (btn)    btn.disabled = true;
  if (btnTxt)  btnTxt.style.display = 'none';
  if (spinner) spinner.style.display = 'inline-block';

  try {
    const response = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    });

    const result = await response.json();
    try {
      localStorage.setItem('skylark_last_question', question);
      localStorage.setItem('skylark_last_answer', JSON.stringify(result));
    } catch (e) {}
    renderAnswer(result);
  } catch (err) {
    renderAnswer({ error: String(err), answer: 'Network error — please try again.', route: 'error', used_llm: false });
  } finally {
    if (btn)    btn.disabled = false;
    if (btnTxt)  btnTxt.style.display = 'inline';
    if (spinner) spinner.style.display = 'none';
  }
}

/**
 * Populate the answer card with the API response.
 * @param {Object} result
 */
function renderAnswer(result) {
  const section   = document.getElementById('answerSection');
  const card      = document.getElementById('answerCard');
  const routeBadge = document.getElementById('answerRoute');
  const llmBadge  = document.getElementById('answerLlmBadge');
  const answerTxt = document.getElementById('answerText');
  const details   = document.getElementById('answerDetails');
  const jsonPre   = document.getElementById('answerJson');

  if (!card) return;

  if (result.error) {
    card.style.display = 'block';
    card.style.borderLeftColor = '#ef4444';
    if (answerTxt) answerTxt.textContent = 'Error: ' + result.error;
    if (section)   section.classList.remove('hidden');
    return;
  }

  const isClarification = result.route === 'needs_clarification';

  card.style.display = 'block';
  card.style.borderLeftColor = isClarification ? '#f59e0b' : '#3b82f6';

  if (routeBadge) {
    routeBadge.textContent = isClarification ? '❓ Clarification Needed' : (result.route || 'general');
    routeBadge.style.background = isClarification ? 'rgba(245,158,11,0.15)' : '';
    routeBadge.style.color = isClarification ? '#fde68a' : '';
  }

  if (llmBadge) {
    if (isClarification) {
      llmBadge.textContent = '🔍 Entity Not Found';
      llmBadge.className = 'rule-badge';
      llmBadge.style.background = 'rgba(245,158,11,0.12)';
      llmBadge.style.color = '#fde68a';
    } else {
      llmBadge.textContent = result.used_llm ? '🤖 AI Generated' : '⚡ Rule-based';
      llmBadge.className   = result.used_llm ? 'llm-badge' : 'rule-badge';
      llmBadge.style.background = '';
      llmBadge.style.color = '';
    }
  }

  if (answerTxt) {
    const rawText = result.answer || '(no answer returned)';
    if (typeof marked !== 'undefined' && typeof marked.parse === 'function') {
      answerTxt.innerHTML = marked.parse(rawText);
    } else {
      answerTxt.textContent = rawText;
    }
    // Animate text fade-in
    answerTxt.style.opacity = '0';
    answerTxt.style.transition = 'opacity 0.4s ease';
    requestAnimationFrame(() => { answerTxt.style.opacity = '1'; });
  }

  // ── Render Dynamic Visual KPI Cards & Charts ──────────
  renderKpiPills(result);
  renderDynamicChart(result);

  // Hide data evidence panel for clarification responses (no analytics payload)
  if (details && jsonPre && result.data && !isClarification && Object.keys(result.data).length > 0) {
    details.style.display = 'block';
    jsonPre.textContent = JSON.stringify(result.data, null, 2);
  } else if (details) {
    details.style.display = 'none';
  }

  if (section) section.classList.remove('hidden');

  // Scroll to the answer card
  card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

/**
 * Render sleek visual KPI pills at the top of the Ask AI answer card.
 */
function renderKpiPills(result) {
  const container = document.getElementById('answerKpis');
  if (!container) return;

  if (result.route === 'needs_clarification' || !result.data) {
    container.style.display = 'none';
    container.innerHTML = '';
    return;
  }

  const d = result.data;
  let pills = [];

  if (result.route === 'pipeline') {
    pills = [
      { label: 'Open Deals', value: d.open_deals ?? '—', color: 'blue' },
      { label: 'Open Pipeline', value: d.formatted_open_pipeline_value || formatCurrency(d.open_pipeline_value), color: 'green' },
      { label: 'Weighted Pipeline', value: d.formatted_weighted_pipeline_value || formatCurrency(d.weighted_pipeline_value), color: 'indigo' },
      { label: 'Win Rate', value: formatPct(d.win_rate_on_closed_deals), color: 'purple' },
    ];
  } else if (result.route === 'revenue') {
    pills = [
      { label: 'Contracted', value: d.formatted_contracted_value || formatCurrency(d.contracted_value), color: 'blue' },
      { label: 'Billed', value: d.formatted_billed_value || formatCurrency(d.billed_value), color: 'indigo' },
      { label: 'Collected', value: d.formatted_collected_value || formatCurrency(d.collected_value), color: 'green' },
      { label: 'Collection Rate', value: formatPct(d.collection_rate), color: 'emerald' },
    ];
  } else if (result.route === 'projects') {
    pills = [
      { label: 'Total Work Orders', value: d.total_work_orders ?? '—', color: 'blue' },
      { label: 'Completed', value: d.completed_work_orders ?? '—', color: 'green' },
      { label: 'Active', value: d.active_work_orders ?? '—', color: 'amber' },
      { label: 'Completion Rate', value: formatPct(d.completion_rate), color: 'indigo' },
    ];
  } else if (result.route === 'leadership_summary') {
    const snap = d.snapshot || d.leadership_summary?.snapshot || {};
    pills = [
      { label: 'Open Pipeline', value: formatCurrency(snap.open_pipeline_value), color: 'blue' },
      { label: 'Billed Value', value: formatCurrency(snap.billed_value), color: 'indigo' },
      { label: 'Collection Rate', value: formatPct(snap.collection_rate), color: 'green' },
      { label: 'Completion Rate', value: formatPct(snap.completion_rate), color: 'purple' },
    ];
  }

  if (pills.length === 0) {
    container.style.display = 'none';
    container.innerHTML = '';
    return;
  }

  container.style.display = 'grid';
  container.innerHTML = pills
    .map(
      (p) => `
    <div class="kpi-mini-card kpi-border-${p.color}">
      <span class="kpi-mini-label">${p.label}</span>
      <span class="kpi-mini-val">${p.value}</span>
    </div>
  `
    )
    .join('');
}

/**
 * Render dynamic Plotly interactive chart matching the question route.
 */
function renderDynamicChart(result) {
  const wrapper = document.getElementById('answerChartWrapper');
  const chartTitle = document.getElementById('answerChartTitle');
  const chartDiv = document.getElementById('answerChart');

  if (!wrapper || !chartDiv || typeof Plotly === 'undefined') return;

  if (result.route === 'needs_clarification' || !result.data) {
    wrapper.style.display = 'none';
    return;
  }

  const d = result.data;
  let chartData = null;
  let layoutTitle = '';

  if (result.route === 'pipeline' && d.stage_breakdown && d.stage_breakdown.length > 0) {
    layoutTitle = 'Deal Funnel Value by Stage';
    const stages = d.stage_breakdown.map((s) => s.deal_stage || s.stage || 'Unknown');
    const values = d.stage_breakdown.map((s) => (s.value || s.deal_value || 0) / 10000000); // Cr
    chartData = [
      {
        x: values,
        y: stages,
        type: 'bar',
        orientation: 'h',
        marker: { color: '#3b82f6' },
      },
    ];
  } else if ((result.route === 'revenue' || result.route === 'sectors') && d.sector_revenue && d.sector_revenue.length > 0) {
    layoutTitle = 'Sector Revenue Breakdown (Billed vs Collected)';
    const sectors = d.sector_revenue.map((s) => s.sector || 'Unknown');
    const billed = d.sector_revenue.map((s) => (s.billed_value || 0) / 10000000);
    const collected = d.sector_revenue.map((s) => (s.collected_value || 0) / 10000000);

    chartData = [
      { name: 'Billed (Cr)', x: sectors, y: billed, type: 'bar', marker: { color: '#6366f1' } },
      { name: 'Collected (Cr)', x: sectors, y: collected, type: 'bar', marker: { color: '#10b981' } },
    ];
  } else if (result.route === 'projects' && d.status_counts) {
    layoutTitle = 'Work Order Execution Status Distribution';
    const labels = Object.keys(d.status_counts);
    const values = Object.values(d.status_counts);
    chartData = [
      {
        labels: labels,
        values: values,
        type: 'pie',
        hole: 0.4,
        marker: { colors: ['#10b981', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6'] },
      },
    ];
  }

  if (!chartData) {
    wrapper.style.display = 'none';
    return;
  }

  wrapper.style.display = 'block';
  if (chartTitle) chartTitle.textContent = '📊 ' + layoutTitle;

  const layout = {
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: 'Inter, sans-serif', color: '#c8d0e0', size: 12 },
    margin: { l: 80, r: 20, t: 20, b: 40 },
    legend: { bgcolor: 'rgba(0,0,0,0)' },
    height: 280,
  };

  Plotly.react(chartDiv, chartData, layout, { responsive: true, displayModeBar: false });
}

function formatCurrency(val) {
  if (val === undefined || val === null) return '—';
  if (val >= 10000000) return 'INR ' + (val / 10000000).toFixed(2) + ' Cr';
  if (val >= 100000) return 'INR ' + (val / 100000).toFixed(2) + ' L';
  return 'INR ' + Number(val).toLocaleString('en-IN');
}

function formatPct(val) {
  if (val === undefined || val === null) return '—';
  if (val > 1) return val.toFixed(1) + '%';
  return (val * 100).toFixed(1) + '%';
}

/* Allow pressing Enter in the ask input to submit & restore saved answer */
document.addEventListener('DOMContentLoaded', () => {
  const input = document.getElementById('askInput');
  if (input) {
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitQuestion();
      }
    });

    // Restore last asked question and answer from localStorage
    try {
      const savedQuestion = localStorage.getItem('skylark_last_question');
      const savedAnswerJson = localStorage.getItem('skylark_last_answer');
      if (savedQuestion && !input.value.trim()) {
        input.value = savedQuestion;
      }
      if (savedAnswerJson) {
        const savedResult = JSON.parse(savedAnswerJson);
        // Only render if answerCard isn't already populated server-side
        const answerTxt = document.getElementById('answerText');
        if (answerTxt && !answerTxt.textContent.trim()) {
          renderAnswer(savedResult);
        }
      }
    } catch (e) {}
  }
});

/* ── Tab switching (Data Explorer) ────────────────────────── */

/**
 * Switch between Deals and Work Orders tabs on the Data Explorer page.
 * @param {'deals'|'wo'} name
 */
function switchTab(name) {
  const panels = { deals: 'panel-deals', wo: 'panel-wo' };
  const btns   = { deals: 'tab-deals',   wo: 'tab-wo'   };

  Object.entries(panels).forEach(([key, panelId]) => {
    const panel = document.getElementById(panelId);
    const btn   = document.getElementById(btns[key]);
    if (!panel || !btn) return;
    if (key === name) {
      panel.classList.remove('hidden');
      btn.classList.add('active');
    } else {
      panel.classList.add('hidden');
      btn.classList.remove('active');
    }
  });
}

/* ── Copy board ID ────────────────────────────────────────── */

/**
 * Copy a board ID to the clipboard and flash confirmation.
 * @param {string} text
 */
function copyText(text) {
  navigator.clipboard.writeText(text).then(() => {
    const els = document.querySelectorAll('.board-id');
    els.forEach((el) => {
      if (el.textContent.trim() === text) {
        const orig = el.textContent;
        el.textContent = '✓ Copied!';
        setTimeout(() => { el.textContent = orig; }, 1500);
      }
    });
  });
}

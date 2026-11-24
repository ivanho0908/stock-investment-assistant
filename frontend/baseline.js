'use strict';
const $ = id => document.getElementById(id);
const money = value => new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'}).format(value);
let profiles = [];
let busy = false;

async function api(path, options = {}) {
  const response = await fetch(path, {...options, signal: AbortSignal.timeout(90000)});
  const body = await response.json();
  if (!response.ok) {
    const detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body);
    throw new Error(detail);
  }
  return body;
}
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function updateProfile() {
  const profile = profiles.find(p => p.profile_id === $('profile').value);
  $('profile-details').replaceChildren();
  for (const [label, value] of [
    ['Budget', money(profile.budget_usd)], ['Risk preference', {low:'Conservative',medium:'Balanced',high:'Aggressive'}[profile.risk_preference]],
    ['Investment horizon', `${profile.investment_horizon_months} months`],
    ['Maximum per stock', `${profile.max_single_stock_weight * 100}%`]
  ]) {
    const row = el('div'); row.append(el('dt', label), el('dd', value)); $('profile-details').append(row);
  }
  $('result').hidden = true; $('empty').hidden = false; $('error').hidden = true;
  $('result-status').textContent = 'Ready when you are.';
}
function renderResult(data) {
  const target = $('result'); target.replaceChildren();
  const mock = data.mode === 'mock';
  $('result-status').textContent = `${mock ? 'MOCK · Synthetic fixture, not a GPT-4o result' : 'GPT-4o · Original baseline response'} · ${data.profile_id || 'Custom'}`;
  if (data.issues.length) target.append(el('div', `Output issues recorded — no automatic corrections: ${data.issues.join('; ')}`, 'issues'));
  const portfolio = data.recommendation;
  if (portfolio) {
    const summary = el('div', undefined, 'summary');
    for (const [label, value] of [['Remaining cash', money(portfolio.remaining_cash_usd)], ['Selected stocks', portfolio.recommended_stocks.length]]) {
      const cell = el('div'); cell.append(el('small', label), el('strong', value)); summary.append(cell);
    }
    target.append(summary);
    // Never normalize invalid model allocations into a seemingly valid chart.
    if (!data.issues.length) {
      const bar = el('div', undefined, 'bar'); bar.setAttribute('aria-label', 'Portfolio allocation');
      const legend = el('div', undefined, 'legend');
      const colors = ['#087e83','#63a5a8','#7f91c1','#c1ab75','#70a585','#dde7e8'];
      const entries = portfolio.recommended_stocks.map(s => [s.ticker,s.allocation_percentage]);
      entries.push(['Cash',portfolio.remaining_cash_usd / data.conditions.budget_usd * 100]);
      entries.forEach(([name, percent], i) => {
        const segment = el('div', undefined, 'segment'); segment.style.width = `${percent}%`; segment.style.backgroundColor = colors[i]; bar.append(segment);
        legend.append(el('span', `${name} ${percent.toFixed(1)}%`));
      }); target.append(bar, legend);
    }
    const wrap = el('div', undefined, 'table-wrap'); const table = el('table');
    const head = el('thead'); const tr = el('tr');
    ['Stock','Amount (USD)','Allocation','Reason'].forEach(text => tr.append(el('th',text))); head.append(tr); table.append(head);
    const tbody = el('tbody');
    portfolio.recommended_stocks.forEach(stock => {const row = el('tr'); [stock.ticker,money(stock.amount_usd),`${stock.allocation_percentage}%`,stock.reason].forEach(text => row.append(el('td',text))); tbody.append(row);});
    table.append(tbody); wrap.append(table); target.append(wrap);
    if (!portfolio.recommended_stocks.length) target.append(el('p','No stock positions in this response.', 'subtle'));
    target.append(el('h3','Basic purchase steps'));
    const steps = el('ol'); portfolio.basic_purchase_steps.forEach(step => steps.append(el('li',step))); target.append(steps);
  } else target.append(el('p','The model output could not be parsed. Review the original response below.', 'issues'));
  const details = el('details'); details.append(el('summary','Original response & run details'), el('pre',JSON.stringify(data,null,2))); target.append(details);
  $('empty').hidden = true; target.hidden = false;
}
$('profile').addEventListener('change', updateProfile);
$('profile-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy) return; busy = true;
  $('submit').disabled = true; $('profile').disabled = true; $('error').hidden = true; $('result').hidden = true;
  $('empty').hidden = true; $('result-status').textContent = 'Generating one baseline response…';
  $('submit').textContent = 'Generating…';
  try {renderResult(await api('/recommend',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({profile_id:$('profile').value})}));}
  catch (error) {$('error').textContent = `Unable to generate: ${error.message}`; $('error').hidden = false; $('result-status').textContent = 'Request failed. Review the error before trying again.';}
  finally {busy = false; $('submit').disabled = false; $('profile').disabled = false; $('submit').textContent = 'Generate allocation ↗';}
});
async function init() {
  try {
    const [profileData,stockData,info] = await Promise.all([api('/profiles'),api('/stocks'),api('/model-info')]);
    profiles = profileData.profiles; $('profile').replaceChildren();
    profiles.forEach(p => {const option = el('option',`${p.profile_id} · ${p.name}`); option.value = p.profile_id; $('profile').append(option);});
    stockData.stocks.forEach(stock => $('tickers').append(el('span',stock.ticker,'chip')));
    $('mode').textContent = info.mode === 'mock' ? '● MOCK MODE · NO API COST' : (info.paid_calls_enabled ? '● LIVE MODE · PAID API' : '● LIVE MODE · PAID CALLS DISABLED');
    $('profile').disabled = false; $('submit').disabled = false; updateProfile();
  } catch(error) {$('error').textContent = `Service initialization failed: ${error.message}. Reload after the server is available.`; $('error').hidden = false; $('mode').textContent = 'Service unavailable';}
}
init();

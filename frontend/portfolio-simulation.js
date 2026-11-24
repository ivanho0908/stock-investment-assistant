'use strict';

const field = id => document.getElementById(id);
const dollars = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});
const hkt = new Intl.DateTimeFormat('en-HK', {
  dateStyle: 'medium', timeStyle: 'medium', timeZone: 'Asia/Hong_Kong',
});
const variants = {baseline: 'Baseline', advanced: 'Advanced'};
let portfolios = [];

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

async function request(path, options) {
  const response = await fetch(path, {...options, cache: 'no-store'});
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Check the simulation inputs.');
  return result;
}

function setCurrentPortfolio() {
  const selected = portfolios.find(item => item.portfolio_id === field('portfolio').value);
  field('portfolio-meta').textContent = selected ? `Portfolio ID ${selected.portfolio_id}` : '';
  field('prepare').disabled = !selected;
  field('preview').hidden = true;
  field('error').hidden = true;
  if (selected) {
    field('amount').value = selected.conditions.budget_usd;
    field('months').value = Math.min(selected.conditions.investment_horizon_months, 12);
    field('status').textContent = 'Set the starting amount and duration, then run the 2025 backtest.';
  } else {
    field('status').textContent = 'No portfolios match. Generate an allocation in chat to get started.';
  }
}

function showPortfolios(preferred) {
  const filter = field('variant').value;
  const options = portfolios.filter(item => filter === 'all' || item.variant === filter);
  field('portfolio').replaceChildren(...options.map(item => {
    const simulated = item.mode === 'mock' ? ' · Mock' : '';
    const option = element('option', `${variants[item.variant]} · ${item.profile_id || 'Custom'} · ${hkt.format(new Date(item.generated_at_hkt))} HKT${simulated}`);
    option.value = item.portfolio_id;
    return option;
  }));
  if (options.some(item => item.portfolio_id === preferred)) field('portfolio').value = preferred;
  field('portfolio').disabled = !options.length;
  setCurrentPortfolio();
}

function drawSeries(id, values, key, format, color, includeZero = false) {
  const canvas = field(id);
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const amounts = values.map(point => point[key]);
  const minimum = Math.min(...amounts);
  const maximum = Math.max(...amounts);
  const padding = (maximum - minimum || Math.max(Math.abs(maximum) * 0.01, 1)) * 0.1;
  const low = minimum - padding;
  const high = includeZero ? 0 : maximum + padding;
  const [left, right, top, bottom] = [100, canvas.width - 28, 14, canvas.height - 28];
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.font = '13px system-ui';
  ctx.fillStyle = '#496673';
  ctx.strokeStyle = '#dbe5e8';
  ctx.textAlign = 'right';
  for (let index = 0; index <= 4; index++) {
    const y = top + index * (bottom - top) / 4;
    ctx.fillText(format(high - index * (high - low) / 4), left - 9, y + 4);
    ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke();
  }
  ctx.beginPath();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  amounts.forEach((amount, index) => {
    const x = left + index * (right - left) / Math.max(1, amounts.length - 1);
    const y = bottom - (amount - low) * (bottom - top) / (high - low);
    if (index === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.textAlign = 'left';
  ctx.fillText(values[0].date, left, canvas.height - 5);
  ctx.textAlign = 'right';
  ctx.fillText(values.at(-1).date, right, canvas.height - 5);
}

function showContributions(allocations) {
  const extent = Math.max(1, ...allocations.map(row => Math.abs(row.gain_usd)));
  const holdings = [...allocations].sort((a, b) => b.gain_usd - a.gain_usd);
  field('contribution-chart').replaceChildren(...holdings.map(holding => {
    const row = document.createElement('li');
    const track = document.createElement('span');
    track.className = 'contribution-track';
    track.setAttribute('aria-hidden', 'true');
    const bar = document.createElement('span');
    bar.className = 'contribution-bar' + (holding.gain_usd < 0 ? ' loss' : '');
    bar.style.left = `${50 + Math.min(0, holding.gain_usd) / extent * 50}%`;
    bar.style.width = `${Math.abs(holding.gain_usd) / extent * 50}%`;
    track.append(bar);
    const amount = element('span', `${holding.gain_usd > 0 ? '+' : ''}${dollars.format(holding.gain_usd)}`);
    amount.className = 'contribution-amount';
    row.append(element('span', holding.ticker), track, amount);
    return row;
  }));
}

function showResults(data) {
  const summary = field('summary');
  summary.replaceChildren();
  for (const [label, value] of [
    ['Starting amount', dollars.format(data.amount_usd)],
    ['Ending value', dollars.format(data.ending_value_usd)],
    ['Total return', `${data.return_percentage.toFixed(2)}%`],
    ['Maximum drawdown', `${data.max_drawdown_percentage.toFixed(2)}%`],
  ]) {
    const item = document.createElement('div');
    item.append(element('small', label), element('strong', value));
    summary.append(item);
  }
  const rows = data.allocations.map(allocation => {
    const row = document.createElement('tr');
    row.append(element('td', allocation.ticker), element('td', dollars.format(allocation.amount_usd)),
               element('td', `${allocation.weight_percentage.toFixed(2)}%`),
               element('td', dollars.format(allocation.ending_value_usd)));
    return row;
  });
  field('allocation-rows').replaceChildren(...rows);
  field('preview').hidden = false;
  field('window').textContent = `${data.entry_date} to ${data.exit_date} · ${data.trading_sessions} trading sessions`;
  drawSeries('value-chart', data.daily_values, 'value_usd', dollars.format, '#087e83');
  drawSeries('drawdown-chart', data.daily_values, 'drawdown_percentage',
             amount => `${amount.toFixed(1)}%`, '#b25942', true);
  showContributions(data.allocations);
  field('status').textContent = 'Backtest complete. Result saved to the evaluation CSV.';
}

field('variant').addEventListener('change', () => showPortfolios(field('portfolio').value));
field('portfolio').addEventListener('change', setCurrentPortfolio);
for (const id of ['amount', 'months']) {
  field(id).addEventListener('input', () => {
    field('preview').hidden = true;
    field('status').textContent = 'Run the simulation to see results for the updated inputs.';
  });
}
field('simulation-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = field('prepare');
  if (button.disabled) return;
  button.disabled = true;
  const controls = ['variant', 'portfolio', 'amount', 'months'].map(field);
  controls.forEach(control => { control.disabled = true; });
  field('status').textContent = 'Running the backtest…';
  field('error').hidden = true;
  field('preview').hidden = true;
  try {
    showResults(await request('/api/portfolio-simulation/run', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        portfolio_id: field('portfolio').value,
        amount_usd: field('amount').valueAsNumber,
        months: field('months').valueAsNumber,
      }),
    }));
  } catch (error) {
    field('status').textContent = 'Backtest stopped.';
    field('error').textContent = error.message;
    field('error').hidden = false;
  } finally {
    controls.forEach(control => { control.disabled = false; });
    button.disabled = false;
  }
});

request('/api/portfolios').then(data => {
  portfolios = data.portfolios;
  showPortfolios(new URLSearchParams(window.location.search).get('portfolio'));
}).catch(error => {
  field('status').textContent = 'Saved portfolios could not be loaded.';
  field('error').textContent = error.message;
  field('error').hidden = false;
});

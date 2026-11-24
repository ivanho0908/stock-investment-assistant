'use strict';
const $ = id => document.getElementById(id);
const money = value => new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:2}).format(value);
const LEGACY_STORAGE_KEY = 'dsai4207.chat.session.v1';
let storageKey = LEGACY_STORAGE_KEY;
let profiles = [];
let state = null;
let busy = false;
let pending = null;
let providerContext = null;
const sessionSlot = (profile, variant) => `${storageKey}.${profile || 'custom'}.${variant}`;

function storedId() {try {return localStorage.getItem(storageKey);} catch {return null;}}
function remember(id) {try {if (id) localStorage.setItem(storageKey,id); else localStorage.removeItem(storageKey);} catch { $('history-note').textContent='Browser storage unavailable';}}
function el(tag,text,className) {const node=document.createElement(tag); if(text!==undefined)node.textContent=text; if(className)node.className=className; return node;}
async function api(path,options={}) {
  const response=await fetch(path,{...options,signal:AbortSignal.timeout(90000),cache:'no-store'});
  if(response.status===204)return null;
  const body=await response.json();
  if(!response.ok){const error=new Error(typeof body.detail==='string'?body.detail:body.detail?.message||JSON.stringify(body.detail||body));error.status=response.status;error.code=body.detail?.code;throw error;}
  return body;
}
function jsonPost(body) {return {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};}
function setBusy(value) {
  busy=value;
  $('send').disabled=value||!state;
  $('message').disabled=value||!state;
  $('profile').disabled=value;
  $('chat-variant').disabled=value||!state;
  $('new-chat').disabled=value;
  document.querySelectorAll('[data-prompt]').forEach(button=>button.disabled=value||!state);
}
function errorMessage(message) {$('error').textContent=message;$('error').hidden=false;}
function profileSummary() {
  if(!state)return;
  const conditions=state.conditions;
  $('profile').value=state.profile_id||'custom';
  $('chat-variant').value=state.variant||'baseline';
  if(conditions) $('profile-details').textContent=`${money(conditions.budget_usd)} · ${conditions.risk_preference} risk · ${conditions.investment_horizon_months} months · ${conditions.max_single_stock_weight*100}% stock cap${state.profile_id?' · comparison profile':' · separate custom scenario'}`;
  else $('profile-details').textContent='Custom scenario · Tell me your budget, risk preference, horizon and stock cap. No defaults assumed.';
  $('history-note').textContent=state.discarded_messages ? 'Uses the latest 20 turns' : 'Uses this conversation’s saved history';
  document.querySelector('[data-prompt]').dataset.prompt=conditions ? `Using my ${state.profile_id||'custom'} conditions, suggest a hypothetical portfolio.` : 'Help me define a custom investor scenario.';
}
function bubble(message) {
  const row=el('article',undefined,`message ${message.role}`);
  const source=message.answer_source==='advanced_allocation'?'ASSISTANT · DATA-BASED ALLOCATION'
    :message.answer_source?'ASSISTANT · HISTORICAL DATA':message.mode==='mock'?'ASSISTANT · SIMULATED':'ASSISTANT · GPT-4o';
  row.append(el('span',message.role==='user'?'YOU':source,'message-label'),el('div',message.content,'bubble'));
  if(message.chart?.png_base64) {
    const chart=el('img',undefined,'chat-chart');
    chart.alt=message.chart.alt;
    chart.src='data:image/png;base64,'+message.chart.png_base64;
    row.append(chart);
  }
  if(message.issues&&message.issues.length)row.append(el('div',`Output issue recorded; portfolio not updated. ${message.issues.join('; ')}`,'output-issues'));
  if(message.role==='assistant'&&message.raw_response){const details=el('details');details.append(el('summary','Response details'),el('pre',JSON.stringify({run_id:message.run_id,historical_evidence:message.historical_evidence,validation:message.validation,raw_response:message.raw_response},null,2)));row.append(details);}
  return row;
}
function renderMessages() {
  const messages=$('messages');
  messages.querySelectorAll('.message').forEach(node=>node.remove());
  $('welcome').hidden=Boolean(state.messages.length);
  state.messages.forEach(message=>messages.append(bubble(message)));
  messages.scrollTop=messages.scrollHeight;
}
function renderResult() {
  const portfolio=state.current_portfolio;
  const target=$('result');target.replaceChildren();
  $('portfolio-empty').hidden=Boolean(portfolio);target.hidden=!portfolio;
  if(!portfolio)return;
  const budget=state.conditions.budget_usd;
  const meta=el('div',undefined,'portfolio-meta');meta.append(el('span',state.portfolio_mode==='mock'?'SIMULATED ALLOCATION':'HYPOTHETICAL ALLOCATION'),el('span',state.profile_id||'CUSTOM SCENARIO'));target.append(meta);
  if(state.current_portfolio_id) {
    const simulate=el('a','Open in Portfolio Simulation');
    simulate.href='/portfolio-simulation.html?portfolio='+encodeURIComponent(state.current_portfolio_id);
    target.append(simulate);
  }
  const card=el('div',undefined,'cash-card');const values=el('div');values.append(el('small','Remaining cash'),el('strong',money(portfolio.remaining_cash)));card.append(values,el('span',`${(portfolio.remaining_cash/budget*100).toFixed(1)}% cash`,'cash-percent'));target.append(card);
  target.append(el('p','ALLOCATION OF INITIAL BUDGET','allocation-title'));
  const entries=portfolio.stocks.map(stock=>[stock.ticker,stock.allocation_percentage]);entries.push(['Cash',portfolio.remaining_cash/budget*100]);
  const colors=['#147f83','#6bafb0','#a1bcbd','#a8a5c2','#c7bb91','#e2ecea'];
  const bar=el('div',undefined,'bar');bar.setAttribute('aria-label','Portfolio allocation');
  const legend=el('div',undefined,'legend');entries.forEach(([ticker,percentage],index)=>{const segment=el('span',undefined,'segment');segment.style.width=`${percentage}%`;segment.style.backgroundColor=colors[index];bar.append(segment);legend.append(el('span',`${ticker} ${percentage.toFixed(1)}%`));});target.append(bar,legend);
  portfolio.stocks.forEach(stock=>{
    const item=el('article',undefined,'stock-card');const top=el('div',undefined,'stock-top');const amount=el('span',money(stock.amount_usd),'stock-amount');amount.append(el('small',`${stock.allocation_percentage.toFixed(1)}%`));top.append(el('span',stock.ticker,'ticker'),amount);item.append(top,el('p',stock.investment_reason));
    const risks=el('details');risks.append(el('summary','Key risks'));const list=el('ul');stock.key_risks.forEach(risk=>list.append(el('li',risk)));risks.append(list);item.append(risks);target.append(item);
  });
  if(!portfolio.stocks.length)target.append(el('p','This hypothetical scenario is entirely in cash.','panel-footnote'));
  if(state.cash_target_percentage!==null&&state.cash_target_percentage!==undefined)target.append(el('p',`Requested minimum cash reserve: ${state.cash_target_percentage}%.`,'panel-footnote'));
}
function applySession(session) {
  state=session;
  remember(session.session_id);
  try {localStorage.setItem(sessionSlot(session.profile_id,session.variant||'baseline'),session.session_id);} catch {}
  profileSummary();renderMessages();renderResult();
}
function canRestore(session) {
  const profile = profiles.find(item => item.profile_id === session.profile_id);
  if (profile && (session.conditions?.budget_usd !== profile.budget_usd ||
      session.conditions?.investment_horizon_months !== profile.investment_horizon_months)) return false;
  const context = session.provider_context;
  return context ? Object.keys(providerContext).every(key => providerContext[key] === context[key])
    : !session.messages.length;
}

function applyProviderInfo(info) {
  providerContext = {mode:info.mode,provider:info.provider,model:info.model};
  storageKey = `${LEGACY_STORAGE_KEY}.${info.mode}.${info.provider}.${info.model}`;
  $('mode').textContent=`● ${info.mode==='mock'?'MOCK':'LIVE'} · ${info.provider.toUpperCase()}`;
  $('mode').title=`${info.model} · ${info.mode==='mock'?'Simulated responses; no API cost':'Live provider responses'}`;
}

async function createConversation(profile, variant = $('chat-variant').value) {
  const created=await api('/api/sessions',jsonPost({profile_id:profile==='custom'?null:profile,variant}));
  if(created.variant!==variant) throw new Error('The running backend did not confirm the selected prompt. Reload after updating the server.');
  applySession(created);pending=null;$('message').value='';$('error').hidden=true;
}
async function switchConversation(profile,variant) {
  let saved;
  try {saved=localStorage.getItem(sessionSlot(profile,variant));} catch {}
  if(saved) {
    try {
      const session=await api(`/api/sessions/${saved}`);
      if((session.profile_id||'custom')===profile && (session.variant||'baseline')===variant && canRestore(session)) {
        applySession(session);pending=null;$('message').value='';$('error').hidden=true;
        return;
      }
    } catch(error) {
      if(error.status!==404 && error.status!==422) throw error;
    }
  }
  await createConversation(profile,variant);
}
function chatRequest(text) {
  return {session_id:state.session_id,request_id:crypto.randomUUID(),message:text,profile_id:state.profile_id,variant:state.variant||'baseline',expected_revision:state.revision};
}

async function sendMessage() {
  const text=$('message').value.trim();if(busy||!state||!text)return;
  setBusy(true);$('error').hidden=true;$('loading').hidden=false;$('welcome').hidden=true;
  const optimistic=bubble({role:'user',content:text});$('messages').append(optimistic);$('messages').scrollTop=$('messages').scrollHeight;
  if(!pending||pending.message!==text||pending.session_id!==state.session_id)pending=chatRequest(text);
  try {
    let reply;
    try {
      reply=await api('/api/chat',jsonPost(pending));
    } catch(error) {
      if(!['provider_context_changed','profile_conditions_changed'].includes(error.code))throw error;
      // The server rejected this request before contacting the provider.
      const profile=state.profile_id||'custom';
      const variant=state.variant||'baseline';
      const [profileData, info] = await Promise.all([api('/api/profiles'), api('/model-info')]);
      profiles = profileData.profiles;
      applyProviderInfo(info);
      await createConversation(profile,variant);
      $('message').value=text;
      pending=chatRequest(text);
      reply=await api('/api/chat',jsonPost(pending));
    }
    const next=PortfolioState.nextPortfolio(state.current_portfolio,reply);
    state={...state,...reply,current_portfolio:next,messages:[...state.messages,
      {role:'user',content:text,request_id:reply.request_id},
      {role:'assistant',content:reply.assistant_message,mode:reply.mode,issues:reply.issues,raw_response:reply.raw_response,run_id:reply.run_id,request_id:reply.request_id,historical_evidence:reply.historical_evidence,answer_source:reply.answer_source,chart:reply.chart,validation:reply.validation}]};
    if(state.messages.length>40){state.discarded_messages+=(state.messages.length-40);state.messages=state.messages.slice(-40);}
    $('message').value='';pending=null;profileSummary();renderMessages();renderResult();
  } catch(error) {
    optimistic.remove();
    if(error.status===409){try{applySession(await api(`/api/sessions/${state.session_id}`));pending=null;}catch{/* Preserve the draft and error for the user. */}}
    errorMessage(`Message not completed: ${error.message} Your draft is kept.`);
  } finally {$('loading').hidden=true;setBusy(false);$('message').focus();}
}
$('chat-form').addEventListener('submit',event=>{event.preventDefault();sendMessage();});
$('message').addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();sendMessage();}});
document.querySelectorAll('[data-prompt]').forEach(button=>button.addEventListener('click',()=>{if(busy)return;$('message').value=button.dataset.prompt;sendMessage();}));
$('profile').addEventListener('change',async()=>{
  const selected=$('profile').value;setBusy(true);
  try{await switchConversation(selected,$('chat-variant').value);}catch(error){profileSummary();errorMessage(`Could not switch profile: ${error.message}`);}finally{setBusy(false);}
});
$('chat-variant').addEventListener('change',async()=>{
  if(busy||!state)return;
  const selected=$('chat-variant').value;
  setBusy(true);
  try {
    await switchConversation($('profile').value,selected);
  } catch(error) {
    profileSummary();
    errorMessage(`Could not switch prompts: ${error.message}`);
  } finally {setBusy(false);}
});
$('new-chat').addEventListener('click',async()=>{
  if(busy)return;setBusy(true);
  try{if(state)await api(`/api/sessions/${state.session_id}`,{method:'DELETE'});remember(null);await createConversation($('profile').value);}catch(error){errorMessage(`Could not reset the conversation: ${error.message}`);}finally{setBusy(false);}
});
async function init() {
  try {
    const [profileData,info]=await Promise.all([api('/api/profiles'),api('/model-info')]);profiles=profileData.profiles;
    applyProviderInfo(info);
    $('profile').replaceChildren();profiles.forEach(p=>{const option=el('option',`${p.profile_id} · ${p.name}`);option.value=p.profile_id;$('profile').append(option);});const custom=el('option','Custom scenario');custom.value='custom';$('profile').append(custom);
    const saved=storedId();
    if(saved){
      try {
        const session=await api(`/api/sessions/${saved}`);
        if(canRestore(session))applySession(session);
        else await createConversation(session.profile_id||'custom',session.variant||'baseline');
      } catch(error){if(error.status!==404&&error.status!==422)throw error;remember(null);await createConversation('P1');}
    }
    else await createConversation('P1');
    $('portfolio-panel').open=!window.matchMedia('(max-width: 720px)').matches;
    setBusy(false);
  }catch(error){errorMessage(`Unable to restore the workspace: ${error.message}. Reload to reconnect.`);$('mode').textContent='Service unavailable';$('new-chat').disabled=false;}
}
init();

(() => {
  'use strict';
  const DATA=JSON.parse(document.getElementById('replica-data').textContent);
  const E=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt=(x,d=1)=>x==null?'Нет данных':Number(x).toLocaleString('ru-RU',{maximumFractionDigits:d});
  const pct=x=>x==null?'Нет данных':fmt(x*100)+'%';
  const rub=x=>x==null?'Нет данных':fmt(x,0)+' ₽';
  const catalog=DATA.funds?.funds?.data||[];
  const pair=DATA.compare?.funds||[];
  const funds=new Map(catalog.map(f=>[String(f.id),f]));
  for(const f of pair) funds.set(String(f.id),{...funds.get(String(f.id)),id:f.id,full_name:f.name,management_company:f.company?.name,rating_group:f.ratingGroup,stars_overall:f.rating?.stars,return_1y:f.returns?.['1y'],actual_ter_pct:f.fees?.actualTerPct,nav:f.nav?.rub,returns_as_of:f.returnsAsOf,detail:f});
  for(const f of DATA.home?.topFunds||[]) {
    const id=String(f.id);if(!funds.has(id))funds.set(id,{...f,full_name:f.name||f.full_name});
  }
  let selected=[];
  try{selected=JSON.parse(localStorage.getItem('finmayak_local_selection')||'[]').map(String).filter(id=>funds.has(id));}catch{}
  const params=new URLSearchParams(location.search);
  if(location.pathname==='/compare'&&params.has('funds'))selected=[...new Set(params.get('funds').split(',').filter(id=>funds.has(id)))].slice(0,5);
  function remember(){try{localStorage.setItem('finmayak_local_selection',JSON.stringify(selected));}catch{}updateTray();}
  function compareUrl(){return '/compare?funds='+encodeURIComponent(selected.join(','));}
  function updateTray(){
    const tray=document.getElementById('selection-tray');
    tray.hidden=!selected.length||location.pathname==='/compare';
    tray.innerHTML=`<span>Выбрано ${selected.length} из 5</span><a href="${compareUrl()}">Сравнить →</a><button aria-label="Очистить сравнение">✕</button>`;
    tray.querySelector('button').onclick=()=>{selected=[];remember();syncButtons();};
  }
  function toggle(id){if(selected.includes(id))selected=selected.filter(x=>x!==id);else if(selected.length<5)selected.push(id);else {showOptions('В сравнении уже 5 фондов',[['Открыть сравнение',()=>location.href=compareUrl()]]);return;}remember();syncButtons();}
  function syncButtons(){document.querySelectorAll('[data-select-fund]').forEach(b=>{const on=selected.includes(b.dataset.selectFund);b.setAttribute(b.getAttribute('role')==='checkbox'?'aria-checked':'aria-pressed',on);b.textContent=on?'В сравнении ✓':'Сравнить';});}
  function showOptions(title,items){
    const d=document.getElementById('filter-dialog');document.getElementById('filter-title').textContent=title;
    const box=document.getElementById('filter-options');box.replaceChildren();
    for(const [label,fn]of items){const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=()=>{d.close();fn();};box.append(b);}
    d.showModal();
  }
  const assistant=document.getElementById('assistant-dialog');
  function openAssistant(){const frame=assistant.querySelector('iframe');if(frame.getAttribute('src')==='about:blank')frame.src='/workspace/guide';assistant.showModal();}
  document.getElementById('open-assistant').onclick=openAssistant;
  document.getElementById('close-assistant').onclick=()=>assistant.close();
  for(const dialog of document.querySelectorAll('dialog'))dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});
  // Recreate navigation behavior, without the public site's analytics or runtime.
  const navItems=[['Рейтинг фондов','/funds'],['Группы фондов','/groups'],['Лидеры','/leaders'],['Рынок','/market'],['База знаний','/learn'],['Методология','/methodology'],['Сравнение',compareUrl()],['Подбор по моей цели','/guide']];
  document.querySelectorAll('button').forEach(b=>{
    if(b.getAttribute('aria-label')==='Другие разделы')b.onclick=()=>showOptions('Другие разделы',navItems.slice(-2).map(([l,u])=>[l,()=>location.href=u]));
    if(b.getAttribute('aria-label')==='Открыть меню')b.onclick=()=>showOptions('Разделы ФинМаяка',navItems.map(([l,u])=>[l,()=>location.href=u]));
    if(b.getAttribute('aria-label')==='Закрыть'&&b.closest('[aria-label="Уведомление об использовании cookie"]'))b.onclick=()=>{b.closest('[role="region"]').remove();try{localStorage.setItem('finmayak_local_cookie','1');}catch{}};
  });
  try{if(localStorage.getItem('finmayak_local_cookie'))document.querySelector('[aria-label="Уведомление об использовании cookie"]')?.remove();}catch{}
  // Original SSR table, with local search, filters and sorting on the captured rows.
  if(location.pathname==='/funds'){
    const table=document.querySelector('table');
    const tbody=table?.querySelector('tbody');
    const entries=tbody?[...tbody.rows].map(row=>{
      const a=row.querySelector('a[href^="/funds/"]');const id=a?.getAttribute('href').split('/').pop();
      const f=funds.get(id)||{};const b=[...row.querySelectorAll('button')].find(b=>b.textContent.trim()==='Сравнить');
      if(b){b.dataset.selectFund=id;b.setAttribute('aria-label','Сравнить '+(a?.textContent||id));b.onclick=e=>{e.stopPropagation();toggle(id);};}
      row.onclick=e=>{if(!e.target.closest('button,a,[role="checkbox"]')&&id)location.href='/funds/'+id;};
      return{row,id,f};
    }):[];
    const input=document.querySelector('input[placeholder="Фонд, тикер, ISIN, УК"]');
    const feedback=document.createElement('p');feedback.className='catalog-feedback';feedback.setAttribute('aria-live','polite');table?.parentElement.before(feedback);
    let filters=Object.fromEntries(['q','group','stars','type','uk','segment','age','size'].map(k=>[k,params.get(k)||(k==='group'?'all':'')])),sort=params.get('sort')||'return_1y',direction=params.get('direction')==='asc'?1:-1;
    function matches(f){
      const group=f.rating_group||'';
      const groupOk=filters.group==='all'||({eq:/акци/,bd:/облигац/,mm:/денежн/,mx:/Смешан/,cm:/Драг|металл/}[filters.group]||/.*/).test(group);
      const age=f.rules_date?(Date.now()-Date.parse(f.rules_date))/(365.25*86400000):null;
      return groupOk&&(!filters.q||[f.full_name,f.ticker,f.isin,f.management_company].join(' ').toLowerCase().includes(filters.q.toLowerCase()))&&(!filters.stars||String(f.stars_overall)===filters.stars)&&(!filters.type||f.fund_type===filters.type)&&(!filters.uk||String(f.management_company_id)===filters.uk)&&(!filters.segment||group===filters.segment)&&(!filters.age||(age!=null&&(filters.age==='young'?age<3:age>=3)))&&(!filters.size||(f.nav!=null&&(filters.size==='small'?f.nav<1e9:f.nav>=1e9)));
    }
    function apply(){
      let visible=0;
      entries.sort((a,b)=>{const av=a.f[sort],bv=b.f[sort];if(av==null)return 1;if(bv==null)return -1;return typeof av==='string'?av.localeCompare(bv,'ru')*direction:(av-bv)*direction;}).forEach(x=>{x.row.hidden=!matches(x.f);if(!x.row.hidden)visible++;tbody.append(x.row);});
      feedback.textContent=`В локальном снимке: ${visible} из ${entries.length} сохранённых строк. Полный каталог оригинала — ${DATA.funds.registryTotal??376} фондов.`;
      const u=new URLSearchParams();for(const [k,v]of Object.entries(filters))if(v&&v!=='all')u.set(k,v);u.set('sort',sort);u.set('direction',direction===1?'asc':'desc');history.replaceState(null,'','/funds?'+u);
      document.querySelectorAll('.local-filter').forEach(b=>b.setAttribute('aria-pressed',b.dataset.group===filters.group));
      const empty=tbody.querySelector('.empty-results');empty?.remove();if(!visible){const tr=document.createElement('tr');tr.className='empty-results';tr.innerHTML=`<td colspan="12">В сохранённой части каталога совпадений нет. Измените фильтры.</td>`;tbody.append(tr);}
    }
    if(input){input.value=filters.q;input.addEventListener('input',()=>{filters.q=input.value;apply();});input.closest('form')?.addEventListener('submit',e=>{e.preventDefault();apply();});}
    const groups={'Все':'all','Облигации':'bd','Акции':'eq','Смешанные':'mx','Денежный рынок':'mm','Драгметаллы':'cm'};
    for(const b of document.querySelectorAll('main button')){
      const t=b.textContent.trim();
      const g=Object.entries(groups).find(([label])=>t===label||t.startsWith(label+' '));
      if(g){b.classList.add('local-filter');b.dataset.group=g[1];b.onclick=()=>{filters.group=g[1];apply();};continue;}
      const set=(key,items)=>b.onclick=()=>showOptions(t,[['Все',()=>{filters[key]='';apply();}],...items.map(([label,val])=>[label,()=>{filters[key]=String(val);apply();}])]);
      if(t==='Рейтинг')set('stars',[1,2,3,4,5].map(x=>['★'.repeat(x),x]));
      if(t==='Тип фонда')set('type',[['Открытый','Открытый'],['Биржевой','Биржевой']]);
      if(t==='УК')set('uk',(DATA.funds.companies||[]).map(x=>[x.name,x.id]));
      if(t==='Сегмент')set('segment',[...new Set(catalog.map(f=>f.rating_group))].map(x=>[x,x]));
      if(t==='Возраст')set('age',[['До 3 лет','young'],['От 3 лет','mature']]);
      if(t==='Размер фонда')set('size',[['До 1 млрд ₽','small'],['От 1 млрд ₽','large']]);
      if(t==='По звёздам'){b.onclick=()=>{sort='stars_overall';direction=-1;apply();};}
      if(t==='Списком'){b.onclick=()=>{sort='return_1y';direction=-1;apply();};}
      if(t.startsWith('Сортировка:'))b.onclick=()=>showOptions('Сортировка',[['Доходность за 1 год','return_1y',-1],['Ниже расходы','actual_ter_pct',1],['Рейтинг','stars_overall',-1],['Размер фонда','nav',-1],['Название','full_name',1]].map(([l,k,d])=>[l,()=>{sort=k;direction=d;b.textContent='Сортировка: '+l;apply();}]));
      if(t.startsWith('Колонки'))b.onclick=()=>showOptions('Колонки', [...table.querySelectorAll('thead th')].map((th,i)=>[th.textContent.trim()||'Столбец '+(i+1),()=>{const hidden=!th.hidden;for(const r of table.rows)if(r.cells[i])r.cells[i].hidden=hidden;}]));
      if(t==='Показывать все фонды')b.onclick=()=>{filters={q:'',group:'all',stars:'',type:'',uk:'',segment:'',age:'',size:''};input.value='';apply();};
    }
    // The capture contains page one; never present the same rows as page two.
    document.querySelectorAll('a[href*="page="]').forEach(a=>{a.onclick=e=>{e.preventDefault();showOptions('Сохранена первая страница каталога', [['Вернуться к сохранённым фондам',()=>{table.scrollIntoView({behavior:'smooth'});}],['Посмотреть оригинал',()=>window.open('https://finmayak.com'+a.getAttribute('href'),'_blank','noopener')]]);};});
    table?.querySelectorAll('thead a').forEach(a=>a.onclick=e=>{e.preventDefault();const p=new URL(a.href).searchParams;sort=p.get('sort')||'return_1y';direction=direction===1?-1:1;apply();});
    apply();syncButtons();
  }
  function metric(label,value){return `<div class="replica-metric"><small>${E(label)}</small><strong>${E(value)}</strong></div>`;}
  function title(f){return f?.ticker?f.ticker+' · '+f.full_name:f?.full_name||'Фонд';}
  function graph(items,period=36){
    const withMonthly=items.filter(f=>f.detail?.monthly?.length);
    if(items.length>1&&withMonthly.length!==items.length)return '<p class="replica-note">Для общего графика не хватает рядов на совпадающие даты. Откройте отдельные карточки: доступные короткие ряды показываются там.</p>';
    const common=withMonthly.length?withMonthly[0].detail.monthly.map(p=>p.month).filter(m=>withMonthly.every(f=>f.detail.monthly.some(p=>p.month===m))).slice(-period):[];
    const series=items.map(f=>{const monthly=f.detail?.monthly;if(monthly?.length){let v=100;return{f,points:[100,...common.map(m=>{v*=1+(monthly.find(p=>p.month===m).fund||0);return v;})]};}return{f,points:(f.sparkline||[]).map(v=>v*100)};}).filter(s=>s.points.length>1);
    if(!series.length)return '<p class="replica-note">Исторический ряд для этих фондов не сохранён.</p>';
    const all=series.flatMap(s=>s.points),min=Math.min(...all)*.98,max=Math.max(...all)*1.02,colors=['#c62a21','#1f8069','#4169b1','#ac823c','#8b5fbf'];
    return `<svg class="replica-graph" role="img" aria-label="Изменение условных 100 рублей по сохранённым историческим точкам" viewBox="0 0 1000 260" preserveAspectRatio="none">${[0,1,2,3].map(i=>`<line x1="0" x2="940" y1="${20+i*65}" y2="${20+i*65}" stroke="#eeeae4"/><text x="950" y="${25+i*65}" font-size="11" fill="#78716a">${fmt(max-(max-min)*i/3)}</text>`).join('')}${series.map((s,i)=>`<polyline fill="none" stroke="${colors[i]}" stroke-width="2" vector-effect="non-scaling-stroke" points="${s.points.map((v,j)=>`${j/(s.points.length-1)*930},${20+(max-v)/(max-min)*195}`).join(' ')}"/>`).join('')}</svg><p class="replica-note">${series.map((s,i)=>`<span style="color:${colors[i]}">● ${E(s.f.ticker||s.f.full_name)}</span>`).join(' &nbsp; ')}<br>Сохранённые исторические точки; начальная условная сумма — 100 ₽. Это прошлое изменение стоимости, а не прогноз.</p>`;
  }
  function renderDetail(id){
    const f=funds.get(id);if(!f)return renderMissing('Карточка не сохранена','Полная карточка этого фонда пока не перенесена в локальную копию.');
    document.getElementById('replica-main').innerHTML=`<div class="replica-breadcrumb"><a href="/funds">Рейтинг фондов</a> / ${E(f.ticker||f.full_name)}</div><p class="replica-note">${E(f.fund_type||'Фонд')} · ${E(f.management_company||'')}</p><h1 class="replica-heading">${E(f.full_name)}</h1><p class="replica-subtitle">${E(f.rating_group||'')} &nbsp; <span style="color:#b6810e">${'★'.repeat(f.stars_overall||0)}</span></p><div class="replica-actions"><button class="replica-button primary" data-select-fund="${E(id)}">Сравнить</button><button class="replica-button" id="simple-explain">Объясни по-простому</button><a class="replica-button" href="https://finmayak.com/funds/${E(id)}" target="_blank" rel="noopener">Карточка на ФинМаяке ↗</a></div><div id="simple-detail" hidden class="replica-card"></div><div class="replica-grid">${metric('Доходность за 1 год',pct(f.return_1y))}${metric('Фактические расходы за год',f.actual_ter_pct==null?'Нет данных':fmt(f.actual_ter_pct,2)+'%')}${metric('СЧА',rub(f.nav))}</div><div class="replica-card" style="margin-top:24px"><h2>Изменение стоимости</h2>${graph([f])}</div><div class="replica-card"><h2>О фонде</h2><p>Управляющая компания: ${E(f.management_company||'Нет данных')}<br>Тикер: ${E(f.ticker||'Нет данных')}<br>ISIN: ${E(f.isin||'Нет данных')}<br>Дата данных по доходности: ${E(f.returns_as_of||'Не сохранена')}</p><p class="replica-note">Карточка собрана по полям публичного снимка. Полная оригинальная разметка этой страницы пока не получена.</p></div>`;
    document.querySelector('[data-select-fund]').onclick=()=>toggle(id);syncButtons();
    document.getElementById('simple-explain').onclick=()=>{const p=document.getElementById('simple-detail');p.hidden=!p.hidden;p.innerHTML=`<h2>Что это значит для вас</h2><p>Вы покупаете долю в общем наборе активов. Его состав описан категорией «${E(f.rating_group||'нет данных')}». Стоимость доли меняется. Доходность за прошлый год не обещает такой же результат в следующем.</p><p>${f.actual_ter_pct==null?'Расходы в снимке не указаны.':`Фактические расходы ${fmt(f.actual_ter_pct,2)}% — около ${rub(100000*f.actual_ter_pct/100)} за год на условные 100 000 ₽ при неизменной стоимости. Эти расходы уже учитываются в стоимости пая.`}</p>`;};
  }
  function renderCompare(){
    const main=document.getElementById('replica-main');const list=selected.map(id=>funds.get(id));
    if(!list.length){main.innerHTML='<h1 class="replica-heading">Сравнение фондов</h1><div class="replica-card"><h2>Выберите фонды для сравнения</h2><p>Отметьте до пяти фондов в рейтинге, чтобы увидеть их рядом.</p><div class="replica-actions"><a href="/funds" class="replica-button primary">Добавить фонд →</a><button id="demo-pair" class="replica-button">Пример: INFL и SUGB</button></div></div>';document.getElementById('demo-pair').onclick=()=>location.href='/compare?funds=152,191';return;}
    const rows=[['Рейтинг',f=>'★'.repeat(f.stars_overall||0)||'Нет данных'],['Группа',f=>f.rating_group],['Доходность за 1 год',f=>pct(f.return_1y)],['Дата доходности',f=>f.returns_as_of||'Нет данных'],['Фактические расходы за год',f=>f.actual_ter_pct==null?'Нет данных':fmt(f.actual_ter_pct,2)+'%'],['Максимальная просадка · окно 36 месяцев',f=>pct(f.detail?.analytics?.maxDrawdown)],['СЧА',f=>rub(f.nav)]];
    main.innerHTML=`<div class="replica-breadcrumb"><a href="/funds">Рейтинг фондов</a> / Сравнение</div><h1 class="replica-heading">Сравнение фондов</h1><div class="replica-actions"><a class="replica-button" href="/funds">+ Добавить фонд</a><button class="replica-button" id="share-compare">Скопировать ссылку</button><button class="replica-button primary" id="explain-compare">Объясни по-простому</button></div><div class="replica-card replica-scroll"><table class="replica-table"><thead><tr><th>Показатель</th>${list.map(f=>`<th><a href="/funds/${E(f.id)}" style="color:#171512;font-size:14px;font-weight:600">${E(title(f))}</a><br><button class="replica-button" style="margin-top:12px;padding:5px 10px" data-remove="${E(f.id)}">Убрать ×</button></th>`).join('')}</tr></thead><tbody>${rows.map(([l,fn])=>`<tr><td>${E(l)}</td>${list.map(f=>`<td>${E(fn(f))}</td>`).join('')}</tr>`).join('')}</tbody></table></div><div class="replica-card"><h2>Изменение стоимости</h2><div class="replica-tabs"><button aria-pressed="true" data-period="36">3 года</button><button aria-pressed="false" data-period="12">1 год</button></div><div id="comparison-graph">${graph(list)}</div></div><div class="replica-card"><h2>Что получаю / чем жертвую</h2><div class="replica-tabs"><button data-priority="fees" aria-pressed="true">Ниже расходы</button><button data-priority="risk" aria-pressed="false">Меньше историческая просадка</button></div><div id="tradeoff-text"></div><p class="replica-note">Фонды из разных групп могут решать разные задачи. Одинаковые звёзды между группами не означают одинаковый риск. Прошлая доходность не гарантирует будущую.</p></div><div class="replica-note">Таблица и график восстановлены из публичных данных; оригинальный экран сравнения не удалось получить в отрисованном виде. Периоды и даты указаны отдельно.</div>`;
    main.querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>{selected=selected.filter(id=>id!==b.dataset.remove);remember();history.replaceState(null,'',compareUrl());renderCompare();});
    main.querySelectorAll('[data-period]').forEach(b=>b.onclick=()=>{main.querySelectorAll('[data-period]').forEach(x=>x.setAttribute('aria-pressed',x===b));document.getElementById('comparison-graph').innerHTML=graph(list,Number(b.dataset.period));});
    function tradeoff(key){const valid=list.filter(f=>key==='fees'?f.actual_ter_pct!=null:f.detail?.analytics?.maxDrawdown!=null);valid.sort((a,b)=>key==='fees'?a.actual_ter_pct-b.actual_ter_pct:a.detail.analytics.maxDrawdown-b.detail.analytics.maxDrawdown);document.getElementById('tradeoff-text').innerHTML=valid.length?`<p>По выбранному показателю первым идёт <strong>${E(valid[0].ticker||valid[0].full_name)}</strong>: ${key==='fees'?fmt(valid[0].actual_ter_pct,2)+'% расходов за год. Меньше расходов оставляет большую долю результата внутри фонда. Это не обещает более высокой доходности и не определяет риск.':pct(valid[0].detail.analytics.maxDrawdown)+' — наибольшее падение от достигнутой вершины в историческом окне 36 месяцев. За такой выбор можно платить более высокими расходами; меньшая прошлая просадка не гарантирует защиты от новых потерь.'}</p>${valid.length<list.length?'<p class="replica-note">Для части фондов показатель не сохранён; они не участвуют в этом упорядочивании.</p>':''}`:'<p>Для сравнения по этому показателю не хватает данных.</p>';}
    main.querySelectorAll('[data-priority]').forEach(b=>b.onclick=()=>{main.querySelectorAll('[data-priority]').forEach(x=>x.setAttribute('aria-pressed',x===b));tradeoff(b.dataset.priority);});tradeoff('fees');
    document.getElementById('explain-compare').onclick=()=>document.getElementById('tradeoff-text').scrollIntoView({behavior:'smooth',block:'center'});
    document.getElementById('share-compare').onclick=async e=>{try{await navigator.clipboard.writeText(location.href);e.target.textContent='Ссылка скопирована';}catch{showOptions('Локальная ссылка',[[location.href,()=>{}]]);}};
  }
  function renderMissing(title,text){document.getElementById('replica-main').innerHTML=`<div class="replica-breadcrumb"><a href="/">Главная</a></div><h1 class="replica-heading">${E(title)}</h1><div class="replica-card"><p>${E(text)}</p><div class="replica-actions"><a class="replica-button" href="javascript:history.back()">Вернуться назад</a><a class="replica-button" href="https://finmayak.com${E(location.pathname)}" target="_blank" rel="noopener">Открыть оригинал ↗</a></div></div>`;}
  if(location.pathname==='/guide'||location.pathname==='/onboarding/guide'){
    document.getElementById('replica-main').innerHTML='<div class="replica-breadcrumb"><a href="/">Главная</a> / Подбор по цели</div><iframe class="inline-guide" title="Подбор фонда по моей цели" src="/workspace/guide"></iframe>';
    document.getElementById('open-assistant').hidden=true;
  }else if(location.pathname==='/compare')renderCompare();
  else if(/^\/funds\/[^/]+$/.test(location.pathname))renderDetail(location.pathname.split('/').pop());
  else if(document.getElementById('replica-main'))renderMissing('Раздел ещё переносится','В локальной копии уже доступны главная, рейтинг, группы, лидеры, база знаний и методология. Для этого экрана оригинальная разметка пока не сохранена.');
  // Keep public educational accordions usable after removing hydration scripts.
  document.querySelectorAll('[data-slot="accordion-trigger"]').forEach(b=>b.onclick=()=>{const panel=document.getElementById(b.getAttribute('aria-controls'));if(panel){const open=b.getAttribute('aria-expanded')!=='true';b.setAttribute('aria-expanded',open);panel.hidden=!open;panel.style.display=open?'block':'none';}});
  remember();
})();

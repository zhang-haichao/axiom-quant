const state = {
  strategies: [],
  report: null,
  jobId: null,
  datasets: [],
  selectedDataset: null,
  selectedDataDetail: null,
  dataChartView: 'price',
  dataRequestKey: null,
  stockUniverse: [],
  selectedStrategy: null,
  libraryStrategy: null,
};

const $ = (id) => document.getElementById(id);

const api = async (url, options = {}) => {
  const response = await fetch(url, {headers: {'Content-Type': 'application/json'}, ...options});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || '请求失败');
  return data;
};

const escapeHtml = (value) => String(value ?? '').replace(/[&<>'"]/g, (character) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;',
}[character]));

const numberValue = (value) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};

const formatPrice = (value) => {
  const parsed = numberValue(value);
  if (parsed === null) return '—';
  return parsed.toLocaleString('zh-CN', {minimumFractionDigits: 2, maximumFractionDigits: parsed < 10 ? 4 : 2});
};

const formatInteger = (value) => {
  const parsed = numberValue(value);
  return parsed === null ? '—' : Math.round(parsed).toLocaleString('zh-CN');
};

const formatCompact = (value) => {
  const parsed = numberValue(value);
  if (parsed === null) return '—';
  return new Intl.NumberFormat('zh-CN', {notation: 'compact', maximumFractionDigits: 2}).format(parsed);
};

const formatPercent = (value, digits = 2) => {
  const parsed = numberValue(value);
  return parsed === null ? '—' : `${parsed >= 0 ? '+' : ''}${(parsed * 100).toFixed(digits)}%`;
};

const marketClass = (value) => {
  const parsed = numberValue(value);
  if (parsed === null || parsed === 0) return '';
  return parsed > 0 ? 'market-up' : 'market-down';
};

const sourceLabel = (source) => ({
  akshare: 'AKShare',
  baostock: 'Baostock',
  tushare: 'TuShare Pro',
  synthetic: '演示数据',
  'synthetic-demo': '演示数据',
}[source] || source || '未知来源');

const intervalLabel = (interval) => ({'1d': '日线', '1m': '1 分钟', '5m': '5 分钟', '15m': '15 分钟'}[interval] || interval);

const jobStatusLabel = (status) => ({queued: '排队中', running: '运行中', completed: '已完成', failed: '失败'}[status] || status || '未知状态');

const jobRateLabel = (value) => {
  const parsed = numberValue(value);
  return parsed === null ? '—' : `${(parsed * 100).toFixed(2)}%`;
};

function jobUniverseLabel(job) {
  const payload = job.payload || {};
  const tested = numberValue(job.result?.metrics?.sample_count);
  if (payload.universe_mode === 'all') return tested === null ? '全部已下载股票' : `全部股票 · ${formatInteger(tested)} 只`;
  if (payload.universe_mode === 'fixed') return `固定前 ${formatInteger(payload.sample_size)} 只`;
  if (payload.universe_mode === 'selected') return `自选 ${formatInteger(payload.selected_symbols?.length || 0)} 只`;
  if (Array.isArray(payload.symbols)) return `旧版自选 ${formatInteger(payload.symbols.length)} 只`;
  return '未记录股票池';
}

function renderJobRow(job) {
  const payload = job.payload || {};
  const config = payload.config || {};
  const resultStrategy = typeof job.result?.strategy === 'string' ? job.result.strategy : job.result?.strategy?.name;
  const strategyName = payload.strategy_name || resultStrategy || '未记录策略（旧任务）';
  const executionMode = payload.execution_mode === 'per_symbol' ? '逐股择时' : payload.execution_mode === 'portfolio' ? '组合选股' : '旧版任务';
  const dateRange = payload.start && payload.end ? `${payload.start} → ${payload.end}` : '未记录日期';
  const source = payload.data_source_filter || payload.source;
  const universe = `${jobUniverseLabel(job)}${source ? ` · ${sourceLabel(source)}` : ''}`;
  const initialCapital = numberValue(config.initial_capital);
  const costParts = [
    `初始资金 ${initialCapital === null ? '—' : `¥${formatInteger(initialCapital)}`}`,
    `佣金 ${jobRateLabel(config.commission_rate)}`,
    `最低佣金 ${numberValue(config.min_commission) === null ? '—' : `¥${formatInteger(config.min_commission)}`}`,
    `印花税 ${jobRateLabel(config.stamp_duty_rate)}`,
    `滑点 ${jobRateLabel(config.slippage_rate)}`,
    config.t_plus_one === true ? 'T+1' : config.t_plus_one === false ? '不限 T+1' : 'T+1 未记录',
  ];
  if (config.benchmark_symbol) costParts.push(`基准 ${config.benchmark_symbol}`);
  const createdAt = String(job.created_at || '未知时间').replace('T', ' ');
  const errorText = String(job.error || '').split(/\r?\n/, 1)[0].trim();
  const error = job.status === 'failed' && errorText ? `<div class="job-error" title="${escapeHtml(errorText)}">${escapeHtml(errorText)}</div>` : '';
  const action = job.status === 'completed' ? `<button type="button" data-job="${escapeHtml(job.id)}">查看报告</button>` : '';
  return `<article class="job-row">
    <div class="job-content">
      <div class="job-title"><strong>${escapeHtml(strategyName)}</strong><span>${escapeHtml(executionMode)}</span></div>
      <div class="job-meta"><span>${escapeHtml(universe)}</span><span>${escapeHtml(intervalLabel(payload.interval || '—'))}</span><span>${escapeHtml(dateRange)}</span></div>
      <div class="job-config-line">${costParts.map((item) => `<span>${escapeHtml(item)}</span>`).join('')}</div>
      ${error}
      <small class="job-identity">任务 ${escapeHtml(job.id)} · 创建于 ${escapeHtml(createdAt)}</small>
    </div>
    <div class="job-side"><span class="job-status ${escapeHtml(job.status)}">${escapeHtml(jobStatusLabel(job.status))}</span>${action}</div>
  </article>`;
}

function dateDefaults() {
  const end = new Date();
  const start = new Date(end);
  start.setFullYear(start.getFullYear() - 2);
  const format = (date) => date.toISOString().slice(0, 10);
  $('start').value = format(start);
  $('end').value = format(end);
  $('data-start').value = format(start);
  $('data-end').value = format(end);
}

function setStatus(target, text, type = '') {
  target.textContent = text;
  target.className = `hint ${type}`;
}

function selectStrategy(name) {
  const item = state.strategies.find((strategy) => strategy.name === name);
  if (!item) return;
  state.selectedStrategy = item.name;
  $('strategy-select').value = item.name;
  $('selected-strategy-name').textContent = item.name;
  $('strategy-description').textContent = item.description || '该策略尚未填写说明，请前往策略库补充。';
  $('strategy-scope').textContent = item.execution_mode === 'per_symbol' ? '逐股择时' : '组合选股';
}

function openStrategyEditor(item, isNew = false) {
  state.libraryStrategy = isNew ? null : item;
  const editable = isNew || item?.editable;
  $('strategy-name').value = item?.name || '';
  $('strategy-name').disabled = !editable;
  $('strategy-name').readOnly = Boolean(editable && !isNew);
  $('strategy-description-input').value = item?.description || '';
  $('strategy-description-input').disabled = !editable;
  $('strategy-execution-mode').value = item?.execution_mode || 'per_symbol';
  $('strategy-execution-mode').disabled = !editable;
  $('strategy-code').value = item?.code || '';
  $('strategy-code').disabled = !editable;
  $('save-strategy').disabled = !editable;
  $('delete-strategy').disabled = !item?.editable;
  $('library-editor-title').textContent = isNew ? '新建策略' : (item?.name || '策略详情');
  $('library-edit-state').textContent = editable ? '可编辑' : '内置只读';
  $('editor-status').textContent = isNew ? '填写定义后保存到策略库' : `${item?.execution_mode === 'per_symbol' ? '逐股择时' : '组合选股'} · ${item?.type === 'example' ? '内置策略' : '用户策略'}`;
}

async function loadStrategies() {
  const data = await api('/api/strategies');
  state.strategies = [...(data.examples || []), ...(data.user || [])];
  const selector = $('strategy-select');
  selector.innerHTML = state.strategies.map((item) => `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)} · ${item.execution_mode === 'per_symbol' ? '逐股择时' : '组合选股'}</option>`).join('');
  const list = $('strategy-list');
  list.innerHTML = state.strategies.map((item) => `<div class="strategy-item ${state.libraryStrategy?.name === item.name ? 'active' : ''}"><div class="strategy-card-head"><span>${item.execution_mode === 'per_symbol' ? '逐股择时' : '组合选股'}</span><small>${item.editable ? '用户' : '内置'}</small></div><h3>${escapeHtml(item.name)}</h3><p>${escapeHtml(item.description || (item.type === 'example' ? '内置可运行示例' : '用户策略 · Python'))}</p><div class="strategy-card-actions"><button class="ghost-button" data-edit-strategy="${escapeHtml(item.name)}">${item.editable ? '编辑' : '查看'}</button><button class="ghost-button" data-load-strategy="${escapeHtml(item.name)}">用于回测</button></div></div>`).join('');
  list.querySelectorAll('[data-edit-strategy]').forEach((button) => { button.onclick = () => openStrategyEditor(state.strategies.find((strategy) => strategy.name === button.dataset.editStrategy)); });
  list.querySelectorAll('[data-load-strategy]').forEach((button) => { button.onclick = () => { selectStrategy(button.dataset.loadStrategy); showSection('workbench'); }; });
  const preferred = state.strategies.find((item) => item.name === state.selectedStrategy)
    || state.strategies.find((item) => item.name === 'MACD 零轴 6/13/5')
    || state.strategies[0];
  if (preferred) selectStrategy(preferred.name);
  if (!state.libraryStrategy && state.strategies[0]) openStrategyEditor(state.strategies[0]);
  syncUniverseControls();
}

async function loadUniverse() {
  state.stockUniverse = await api(`/api/data/universe?interval=${encodeURIComponent($('interval').value)}`);
  const selectedBefore = new Set([...$('selected-symbols').selectedOptions].map((option) => option.value));
  $('selected-symbols').innerHTML = state.stockUniverse.map((item) => `<option value="${escapeHtml(item.symbol)}"${selectedBefore.has(item.symbol) ? ' selected' : ''}>${escapeHtml(item.name)}（${escapeHtml(item.symbol)}） · ${sourceLabel(item.source)}</option>`).join('');
  syncUniverseControls();
}

function syncUniverseControls() {
  const mode = $('universe-mode').value;
  const count = state.stockUniverse.length;
  $('sample-size-field').hidden = mode !== 'fixed';
  $('selected-universe-field').hidden = mode !== 'selected';
  if (mode === 'all') {
    $('universe-summary').textContent = count ? `将回测数据中心全部 ${count} 只已下载股票。` : '数据中心还没有可回测股票，请先前往数据中心下载。';
  } else if (mode === 'fixed') {
    const requested = Number($('sample-size').value);
    $('universe-summary').textContent = count ? `按代码稳定排序，回测前 ${Math.min(requested, count)} / ${count} 只股票。` : '数据中心还没有可回测股票，请先前往数据中心下载。';
  } else {
    const selected = [...$('selected-symbols').selectedOptions];
    $('universe-summary').textContent = selected.length ? `已选择 ${selected.length} 只：${selected.slice(0, 3).map((option) => option.textContent.split(' · ')[0]).join('、')}${selected.length > 3 ? '…' : ''}` : '请从数据中心已下载股票中至少选择一只。';
  }
  $('run-backtest').disabled = !count || !state.selectedStrategy || (mode === 'selected' && !$('selected-symbols').selectedOptions.length);
}

function updateDataOverview(rows) {
  const symbols = new Set(rows.map((row) => row.symbol));
  const recordCount = rows.reduce((total, row) => total + (numberValue(row.rows) || 0), 0);
  const realCount = rows.filter((row) => !String(row.source).startsWith('synthetic')).length;
  $('data-dataset-count').textContent = rows.length.toLocaleString('zh-CN');
  $('data-symbol-count').textContent = symbols.size.toLocaleString('zh-CN');
  $('data-record-count').textContent = formatCompact(recordCount);
  $('data-real-count').textContent = realCount.toLocaleString('zh-CN');
}

function datasetIdentity(row) {
  return `${row.symbol}|${row.interval}`;
}

function filteredDatasets() {
  const query = $('dataset-search').value.trim().toLowerCase();
  const kind = $('dataset-kind-filter').value;
  return state.datasets.filter((row) => {
    const matchesQuery = !query || String(row.symbol).toLowerCase().includes(query) || String(row.name || '').toLowerCase().includes(query);
    return matchesQuery && (kind === 'all' || row.kind === kind);
  });
}

function renderCache() {
  const rows = filteredDatasets();
  $('cache-count').textContent = rows.length === state.datasets.length ? `${rows.length} 个数据集` : `${rows.length} / ${state.datasets.length} 个`;
  $('cache-table').innerHTML = rows.length ? rows.map((row) => {
    const active = state.selectedDataset && datasetIdentity(row) === datasetIdentity(state.selectedDataset);
    const change = numberValue(row.daily_change);
    const kindInitial = row.kind === 'stock' ? '股' : row.kind === 'etf' ? '基' : '指';
    const quality = numberValue(row.data_completeness);
    const demo = String(row.source).startsWith('synthetic');
    return `<tr class="${active ? 'active' : ''}" data-dataset-symbol="${escapeHtml(row.symbol)}" data-dataset-interval="${escapeHtml(row.interval)}">
      <td><div class="dataset-name"><span class="dataset-avatar">${kindInitial}</span><div><strong>${escapeHtml(row.name || '待识别标的')}</strong><small>${escapeHtml(row.symbol)} · ${escapeHtml(intervalLabel(row.interval))}</small></div></div></td>
      <td><div class="dataset-range"><strong>${escapeHtml(row.start_date || '—')}</strong><small>至 ${escapeHtml(row.end_date || '—')}</small></div></td>
      <td><div class="dataset-price"><strong>${formatPrice(row.latest_close)}</strong><small class="${marketClass(change)}">${formatPercent(change)}</small></div></td>
      <td><div class="dataset-range"><strong>${formatInteger(row.rows)} 条</strong><small>完整度 ${quality === null ? '—' : `${(quality * 100).toFixed(1)}%`}</small></div></td>
      <td><span class="source-mini ${demo ? 'demo' : ''}">${escapeHtml(sourceLabel(row.source))}</span><br><span class="kind-badge ${escapeHtml(row.kind)}">${escapeHtml(row.kind_label || row.kind)}</span></td>
    </tr>`;
  }).join('') : '<tr><td colspan="5" class="empty-cell">没有符合筛选条件的数据集</td></tr>';
  $('cache-table').querySelectorAll('[data-dataset-symbol]').forEach((row) => {
    row.onclick = () => selectDataset(row.dataset.datasetSymbol, row.dataset.datasetInterval);
  });
}

async function loadCache(preferredSelection = null) {
  const rows = await api('/api/data/cache');
  state.datasets = rows;
  updateDataOverview(rows);
  renderCache();
  if (!rows.length) {
    state.selectedDataset = null;
    state.selectedDataDetail = null;
    $('data-detail-content').hidden = true;
    $('data-detail-empty').hidden = false;
    return;
  }
  let target = null;
  if (preferredSelection) {
    target = rows.find((row) => row.symbol === preferredSelection.symbol && row.interval === preferredSelection.interval);
  }
  if (!target && state.selectedDataset) {
    target = rows.find((row) => datasetIdentity(row) === datasetIdentity(state.selectedDataset));
  }
  if (!target) target = rows[0];
  await selectDataset(target.symbol, target.interval);
}

function profileFact(label, value) {
  if (value === null || value === undefined || value === '') return '';
  return `<span class="profile-fact"><span>${escapeHtml(label)}</span><b>${escapeHtml(value)}</b></span>`;
}

function formatMarketCap(value) {
  const parsed = numberValue(value);
  if (parsed === null) return value || '—';
  return parsed >= 100000000 ? `${(parsed / 100000000).toFixed(2)} 亿元` : formatCompact(parsed);
}

function dataMetric(label, value, note = '', className = '') {
  return `<div class="data-metric"><span>${escapeHtml(label)}</span><strong class="${className}">${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small></div>`;
}

function renderDataDetail(detail) {
  const instrument = detail.instrument || {};
  const dataset = detail.dataset || {};
  const summary = detail.summary || {};
  const records = detail.records || [];
  $('data-detail-empty').hidden = true;
  $('data-detail-content').hidden = false;
  $('selected-symbol-name').textContent = instrument.name || dataset.name || '待识别标的';
  $('selected-symbol-code').textContent = `${instrument.symbol || dataset.symbol} · ${intervalLabel(dataset.interval)}`;
  $('selected-symbol-meta').innerHTML = `<span class="kind-badge ${escapeHtml(instrument.kind)}">${escapeHtml(instrument.kind_label || instrument.kind)}</span><span class="kind-badge">${escapeHtml(instrument.board || '研究标的')}</span>`;
  const source = dataset.source || 'unknown';
  $('data-source-badge').textContent = `${sourceLabel(source)} · ${summary.rows || 0} 条`;
  $('data-source-badge').className = `source-badge ${String(source).startsWith('synthetic') ? 'demo' : ''}`;
  $('selected-profile').innerHTML = [
    profileFact('交易场所', instrument.exchange),
    profileFact('所属板块', instrument.board),
    profileFact('行业', instrument.industry),
    profileFact('上市日期', instrument.listing_date),
    profileFact('总市值', instrument.market_cap ? formatMarketCap(instrument.market_cap) : null),
    profileFact('流通市值', instrument.float_market_cap ? formatMarketCap(instrument.float_market_cap) : null),
    profileFact('数据更新', String(dataset.updated_at || '').replace('T', ' ')),
  ].join('');
  $('data-detail-metrics').innerHTML = [
    dataMetric('最新收盘', `¥${formatPrice(summary.latest_close)}`, `当期 ${formatPercent(summary.daily_change)}`, marketClass(summary.daily_change)),
    dataMetric('区间收益', formatPercent(summary.period_return), `${summary.start_date || '—'} 起`, marketClass(summary.period_return)),
    dataMetric('年化收益', formatPercent(summary.annual_return), '按当前频率估算', marketClass(summary.annual_return)),
    dataMetric('最大回撤', formatPercent(summary.max_drawdown), '峰值至谷底', 'market-down'),
    dataMetric('年化波动', formatPercent(summary.annualized_volatility), '收益风险尺度'),
    dataMetric('区间高 / 低', `${formatPrice(summary.period_high)} / ${formatPrice(summary.period_low)}`, `${summary.trading_days || 0} 个交易日`),
    dataMetric('平均成交量', formatCompact(summary.average_volume), `最新 ${formatCompact(summary.latest_volume)}`),
    dataMetric('数据完整度', summary.data_completeness === null ? '—' : `${(summary.data_completeness * 100).toFixed(1)}%`, `${formatInteger(summary.rows)} 条 OHLCV`),
  ].join('');
  $('data-range-caption').textContent = `${summary.start_date || '—'} — ${summary.end_date || '—'} · ${intervalLabel(dataset.interval)}`;
  $('data-row-count').textContent = `显示最近 ${Math.min(120, records.length)} / ${formatInteger(summary.rows)} 条`;
  const preview = [...records].reverse().slice(0, 120);
  $('data-preview').innerHTML = preview.length ? preview.map((row) => `<tr>
    <td>${escapeHtml(row.date)}</td><td>${formatPrice(row.open)}</td><td>${formatPrice(row.high)}</td><td>${formatPrice(row.low)}</td><td>${formatPrice(row.close)}</td>
    <td class="${marketClass(row.change_pct)}">${formatPercent(row.change_pct)}</td><td>${formatPercent(row.amplitude_pct)}</td><td>${formatInteger(row.volume)}</td>
  </tr>`).join('') : '<tr><td colspan="8" class="empty-cell">暂无行情</td></tr>';
  renderCache();
  if ($('section-data').classList.contains('active')) renderDataChart();
}

async function selectDataset(symbol, interval) {
  const target = state.datasets.find((row) => row.symbol === symbol && row.interval === interval);
  if (!target) return;
  state.selectedDataset = target;
  state.dataRequestKey = datasetIdentity(target);
  const requestKey = state.dataRequestKey;
  renderCache();
  $('data-detail-content').hidden = true;
  $('data-detail-empty').hidden = false;
  $('data-detail-empty').innerHTML = '<strong>正在载入行情与统计…</strong><span>计算均线、收益、波动和回撤。</span>';
  try {
    const detail = await api(`/api/data/${encodeURIComponent(symbol)}/${encodeURIComponent(interval)}?limit=5000`);
    if (state.dataRequestKey !== requestKey) return;
    state.selectedDataDetail = detail;
    renderDataDetail(detail);
  } catch (error) {
    if (state.dataRequestKey !== requestKey) return;
    $('data-detail-empty').innerHTML = `<strong>数据集读取失败</strong><span>${escapeHtml(error.message)}</span>`;
  }
}

function chartBaseLayout() {
  return {
    autosize: true,
    height: 520,
    margin: {l: 58, r: 24, t: 64, b: 48},
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(9,16,21,.48)',
    font: {family: 'Segoe UI, sans-serif', color: '#8fa0aa', size: 11},
    legend: {orientation: 'h', x: 0, y: 1.12, bgcolor: 'rgba(0,0,0,0)', font: {size: 10}},
    hoverlabel: {bgcolor: '#17232c', bordercolor: '#3a515e', font: {color: '#e8eff2'}},
    hovermode: 'x unified',
    uirevision: state.selectedDataset ? datasetIdentity(state.selectedDataset) + state.dataChartView : 'data-chart',
  };
}

function axisStyle(extra = {}) {
  return {gridcolor: 'rgba(70,91,103,.28)', zerolinecolor: 'rgba(70,91,103,.4)', linecolor: '#2a3a45', tickfont: {size: 10}, ...extra};
}

function renderPriceChart(records, instrument) {
  const dates = records.map((row) => row.date);
  const volumeColors = records.map((row) => numberValue(row.close) >= numberValue(row.open) ? 'rgba(255,128,110,.65)' : 'rgba(82,208,186,.62)');
  const traces = [
    {type: 'candlestick', name: instrument.name || '价格', x: dates, open: records.map((row) => row.open), high: records.map((row) => row.high), low: records.map((row) => row.low), close: records.map((row) => row.close), increasing: {line: {color: '#ff806e'}, fillcolor: 'rgba(255,128,110,.55)'}, decreasing: {line: {color: '#52d0ba'}, fillcolor: 'rgba(82,208,186,.5)'}, yaxis: 'y', hoverlabel: {namelength: 18}},
    {type: 'scatter', mode: 'lines', name: 'MA5', x: dates, y: records.map((row) => row.ma5), line: {color: '#e8b35b', width: 1.4}, yaxis: 'y', hovertemplate: 'MA5 %{y:.3f}<extra></extra>'},
    {type: 'scatter', mode: 'lines', name: 'MA20', x: dates, y: records.map((row) => row.ma20), line: {color: '#77b7ff', width: 1.5}, yaxis: 'y', hovertemplate: 'MA20 %{y:.3f}<extra></extra>'},
    {type: 'scatter', mode: 'lines', name: 'MA60', x: dates, y: records.map((row) => row.ma60), line: {color: '#d5adff', width: 1.3}, yaxis: 'y', hovertemplate: 'MA60 %{y:.3f}<extra></extra>'},
    {type: 'bar', name: '成交量', x: dates, y: records.map((row) => row.volume), marker: {color: volumeColors}, yaxis: 'y2', hovertemplate: '成交量 %{y:,.0f}<extra></extra>'},
    {type: 'scatter', mode: 'lines', name: '量均线 MA5', x: dates, y: records.map((row) => row.volume_ma5), line: {color: '#c3ced3', width: 1.1}, yaxis: 'y2', hovertemplate: '量 MA5 %{y:,.0f}<extra></extra>'},
  ];
  const layout = chartBaseLayout();
  layout.xaxis = axisStyle({type: 'date', rangeslider: {visible: false}, rangebreaks: [{bounds: ['sat', 'mon']}], rangeselector: {buttons: [{count: 1, label: '1月', step: 'month', stepmode: 'backward'}, {count: 3, label: '3月', step: 'month', stepmode: 'backward'}, {count: 6, label: '6月', step: 'month', stepmode: 'backward'}, {count: 1, label: '1年', step: 'year', stepmode: 'backward'}, {step: 'all', label: '全部'}], bgcolor: '#17232c', activecolor: '#2d635d', font: {color: '#b6c4ca', size: 9}, x: 0, y: 1.12}});
  layout.yaxis = axisStyle({domain: [0.30, 1], title: {text: '价格', font: {size: 10}}, tickformat: ',.2f'});
  layout.yaxis2 = axisStyle({domain: [0, 0.20], title: {text: '成交量', font: {size: 10}}, tickformat: '~s'});
  layout.bargap = 0.12;
  return {traces, layout, title: '价格趋势、均线与成交量'};
}

function renderRiskChart(records) {
  const dates = records.map((row) => row.date);
  const returns = records.map((row) => numberValue(row.change_pct) === null ? null : row.change_pct * 100);
  const drawdowns = records.map((row) => numberValue(row.drawdown) === null ? null : row.drawdown * 100);
  const traces = [
    {type: 'bar', name: '单期收益', x: dates, y: returns, marker: {color: returns.map((value) => value !== null && value >= 0 ? 'rgba(255,128,110,.75)' : 'rgba(82,208,186,.72)')}, yaxis: 'y', hovertemplate: '%{x}<br>收益 %{y:.2f}%<extra></extra>'},
    {type: 'scatter', mode: 'lines', name: '动态回撤', x: dates, y: drawdowns, line: {color: '#ff806e', width: 1.5}, fill: 'tozeroy', fillcolor: 'rgba(255,128,110,.12)', yaxis: 'y2', hovertemplate: '%{x}<br>回撤 %{y:.2f}%<extra></extra>'},
  ];
  const layout = chartBaseLayout();
  layout.xaxis = axisStyle({type: 'date', rangebreaks: [{bounds: ['sat', 'mon']}], rangeslider: {visible: true, thickness: 0.05, bgcolor: '#101a21'}});
  layout.yaxis = axisStyle({domain: [0.57, 1], title: {text: '单期收益 %', font: {size: 10}}, ticksuffix: '%', zeroline: true, zerolinecolor: '#52646e'});
  layout.yaxis2 = axisStyle({domain: [0.08, 0.40], title: {text: '回撤 %', font: {size: 10}}, ticksuffix: '%'});
  layout.bargap = 0.1;
  return {traces, layout, title: '收益序列与动态回撤'};
}

function renderDistributionChart(records) {
  const returns = records.map((row) => numberValue(row.change_pct)).filter((value) => value !== null).map((value) => value * 100);
  const amplitude = records.map((row) => numberValue(row.amplitude_pct) === null ? null : row.amplitude_pct * 100);
  const volumes = records.map((row) => row.volume);
  const colorValues = records.map((row) => numberValue(row.change_pct) === null ? 0 : row.change_pct * 100);
  const maxColor = Math.max(1, ...colorValues.map((value) => Math.abs(value)));
  const traces = [
    {type: 'histogram', name: '收益分布', x: returns, nbinsx: 42, histnorm: 'probability density', marker: {color: 'rgba(119,183,255,.72)', line: {color: '#77b7ff', width: 0.5}}, xaxis: 'x', yaxis: 'y', hovertemplate: '收益区间 %{x:.2f}%<br>密度 %{y:.3f}<extra></extra>'},
    {type: 'scattergl', mode: 'markers', name: '振幅 × 成交量', x: amplitude, y: volumes, text: records.map((row) => row.date), marker: {size: 7, opacity: 0.72, color: colorValues, colorscale: [[0, '#52d0ba'], [0.5, '#8fa0aa'], [1, '#ff806e']], cmin: -maxColor, cmax: maxColor, colorbar: {title: {text: '涨跌 %', font: {size: 9}}, thickness: 10, len: 0.62, x: 1.01}}, xaxis: 'x2', yaxis: 'y2', hovertemplate: '%{text}<br>振幅 %{x:.2f}%<br>成交量 %{y:,.0f}<extra></extra>'},
  ];
  const layout = chartBaseLayout();
  layout.hovermode = 'closest';
  layout.xaxis = axisStyle({domain: [0, 0.43], title: {text: '单期收益 %', font: {size: 10}}, ticksuffix: '%'});
  layout.yaxis = axisStyle({domain: [0, 1], title: {text: '概率密度', font: {size: 10}}});
  layout.xaxis2 = axisStyle({domain: [0.56, 1], title: {text: '振幅 %', font: {size: 10}}, ticksuffix: '%'});
  layout.yaxis2 = axisStyle({domain: [0, 1], anchor: 'x2', title: {text: '成交量', font: {size: 10}}, tickformat: '~s'});
  layout.annotations = [{text: '收益分布', x: 0.2, y: 1.08, xref: 'paper', yref: 'paper', showarrow: false, font: {color: '#d8e2e5', size: 12}}, {text: '振幅与成交量关系', x: 0.79, y: 1.08, xref: 'paper', yref: 'paper', showarrow: false, font: {color: '#d8e2e5', size: 12}}];
  layout.shapes = [{type: 'line', xref: 'x', yref: 'paper', x0: 0, x1: 0, y0: 0, y1: 1, line: {color: '#596c76', width: 1, dash: 'dot'}}];
  return {traces, layout, title: '收益分布、振幅与成交量'};
}

function renderDataChart() {
  const chart = $('data-chart');
  const detail = state.selectedDataDetail;
  if (!detail || !detail.records?.length) return;
  if (!window.Plotly) {
    chart.innerHTML = '<div class="chart-unavailable">Plotly 图表组件未加载，原始数据仍可在下方查看。</div>';
    return;
  }
  let figure;
  if (state.dataChartView === 'risk') figure = renderRiskChart(detail.records);
  else if (state.dataChartView === 'distribution') figure = renderDistributionChart(detail.records);
  else figure = renderPriceChart(detail.records, detail.instrument || {});
  $('data-chart-title').textContent = figure.title;
  const filename = `${detail.instrument?.name || detail.dataset.symbol}_${detail.dataset.interval}_${state.dataChartView}`;
  Plotly.react(chart, figure.traces, figure.layout, {responsive: true, displaylogo: false, scrollZoom: true, modeBarButtonsToRemove: ['lasso2d', 'select2d'], toImageButtonOptions: {format: 'png', filename, scale: 2}});
}

function formatMetric(key, value) {
  const percentages = ['total_return', 'annual_return', 'max_drawdown', 'volatility', 'win_rate', 'average_return', 'median_return', 'min_return', 'max_return', 'return_std'];
  if (percentages.includes(key)) return `${(Number(value) * 100).toFixed(2)}%`;
  if (key === 'sharpe') return Number(value).toFixed(2);
  if (key.includes('capital') || key.includes('equity')) return `¥${Number(value).toLocaleString(undefined, {maximumFractionDigits: 0})}`;
  return Number(value).toLocaleString(undefined, {maximumFractionDigits: 0});
}

function renderReport(report) {
  state.report = report;
  const isBatch = report.execution_mode === 'per_symbol';
  if (isBatch) {
    const rows = [...(report.symbol_results || [])].sort((left, right) => Number(right.total_return) - Number(left.total_return));
    const bySymbol = Object.fromEntries(rows.map((item) => [item.symbol, item]));
    const best = bySymbol[report.metrics.max_return_symbol] || rows[0];
    const worst = bySymbol[report.metrics.min_return_symbol] || rows[rows.length - 1];
    const metricRows = [
      ['回测股票', formatInteger(report.metrics.sample_count)],
      ['个股胜率', formatPercent(report.metrics.win_rate)],
      ['平均收益', formatPercent(report.metrics.average_return)],
      ['中位收益', formatPercent(report.metrics.median_return)],
      ['收益波动', formatPercent(report.metrics.return_std)],
      ['最佳个股', `${best?.name || best?.symbol || '—'} · ${formatPercent(best?.total_return)}`],
      ['最差个股', `${worst?.name || worst?.symbol || '—'} · ${formatPercent(worst?.total_return)}`],
    ];
    $('metrics').innerHTML = metricRows.map(([label, value], index) => `<div class="metric ${index === 6 ? 'negative' : ''}"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join('');
    const finalMean = report.equity_curve?.at(-1)?.total;
    $('chart-caption').textContent = finalMean ? `平均终值 ¥${Number(finalMean).toLocaleString('zh-CN', {maximumFractionDigits: 0})}` : '按个股净值等权平均';
    $('distribution-caption').textContent = `${formatInteger(rows.length)} 只股票 · 悬停查看区间`;
    $('result-table-title').textContent = '逐股收益排行榜';
    $('trade-count').textContent = `${rows.length} 只`;
    $('result-table-head').innerHTML = '<th>股票名称</th><th>代码</th><th>收益率</th><th>最大回撤</th><th>交易数</th><th>数据源</th>';
    $('trades').innerHTML = rows.length ? rows.map((item) => `<tr><td><strong>${escapeHtml(item.name || '待识别股票')}</strong></td><td><code>${escapeHtml(item.symbol)}</code></td><td class="${marketClass(item.total_return)}">${formatPercent(item.total_return)}</td><td>${formatPercent(-Math.abs(Number(item.max_drawdown) || 0))}</td><td>${formatInteger(item.trade_count)}</td><td>${escapeHtml(sourceLabel(item.source))}</td></tr>`).join('') : '<tr><td colspan="6" class="empty-cell">没有成功的逐股样本</td></tr>';
    renderBatchDistribution(rows);
  } else {
    const metrics = [['总收益', 'total_return'], ['基准收益', 'benchmark_return'], ['年化收益', 'annual_return'], ['最大回撤', 'max_drawdown'], ['夏普比率', 'sharpe'], ['交易胜率', 'win_rate']];
    $('metrics').innerHTML = metrics.map(([label, key]) => `<div class="metric ${key === 'max_drawdown' && report.metrics[key] > 0.2 ? 'negative' : ''}"><span>${label}</span><strong>${formatMetric(key, report.metrics[key] || 0)}</strong></div>`).join('');
    $('chart-caption').textContent = `最终净值 ¥${Number(report.metrics.final_equity).toLocaleString(undefined, {maximumFractionDigits: 0})}`;
    $('distribution-caption').textContent = '组合策略不拆分个股收益';
    $('return-distribution').innerHTML = '<div class="chart-unavailable">组合选股策略以整体净值评估，不展示逐股收益分布。</div>';
    $('result-table-title').textContent = '组合交易明细';
    const trades = report.trades || [];
    $('trade-count').textContent = `${trades.length} 笔`;
    $('result-table-head').innerHTML = '<th>时间</th><th>标的</th><th>方向</th><th>数量</th><th>价格</th><th>成交额</th><th>已实现盈亏</th>';
    $('trades').innerHTML = trades.length ? trades.map((trade) => `<tr><td>${escapeHtml(trade.timestamp)}</td><td>${escapeHtml(trade.symbol)}</td><td class="${trade.side}">${trade.side === 'buy' ? '买入' : '卖出'}</td><td>${trade.quantity}</td><td>${trade.price}</td><td>${Number(trade.value).toLocaleString()}</td><td>${trade.realized_pnl ?? '—'}</td></tr>`).join('') : '<tr><td colspan="7" class="empty-cell">策略没有产生交易</td></tr>';
  }
  drawChart(report.equity_curve || []);
  $('download-report').disabled = false;
}

function renderBatchDistribution(rows) {
  const target = $('return-distribution');
  if (!window.Plotly || !rows.length) {
    target.innerHTML = '<div class="chart-unavailable">暂无可绘制的个股收益样本。</div>';
    return;
  }
  const values = rows.map((item) => Number(item.total_return) * 100);
  const trace = {type: 'histogram', x: values, nbinsx: Math.min(42, Math.max(8, Math.round(Math.sqrt(values.length) * 2))), marker: {color: 'rgba(119,183,255,.76)', line: {color: '#77b7ff', width: .7}}, hovertemplate: '收益区间 %{x:.2f}%<br>股票数 %{y}<extra></extra>'};
  const layout = chartBaseLayout();
  layout.margin = {l: 46, r: 18, t: 20, b: 44};
  layout.xaxis = axisStyle({title: {text: '个股收益率', font: {size: 10}}, ticksuffix: '%', zeroline: true, zerolinecolor: '#6e818b'});
  layout.yaxis = axisStyle({title: {text: '股票数', font: {size: 10}}, rangemode: 'tozero'});
  layout.bargap = .08;
  Promise.resolve(Plotly.react(target, [trace], layout, {responsive: true, displaylogo: false, displayModeBar: false}))
    .then(() => Plotly.Plots.resize(target));
}

function drawChart(points) {
  const canvas = $('equity-chart');
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(rect.width, 300);
  const height = 230;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const context = canvas.getContext('2d');
  context.scale(ratio, ratio);
  context.clearRect(0, 0, width, height);
  if (!points.length) return;
  const values = points.map((point) => Number(point.total));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  context.strokeStyle = '#2a3a45';
  context.lineWidth = 1;
  for (let index = 1; index < 4; index += 1) {
    const y = 20 + (height - 38) * index / 4;
    context.beginPath(); context.moveTo(0, y); context.lineTo(width, y); context.stroke();
  }
  context.strokeStyle = '#52d0ba';
  context.lineWidth = 2;
  context.beginPath();
  values.forEach((value, index) => {
    const x = index / (values.length - 1 || 1) * (width - 8) + 4;
    const y = height - 20 - (value - min) / range * (height - 45);
    index ? context.lineTo(x, y) : context.moveTo(x, y);
  });
  context.stroke();
  context.fillStyle = '#8fa0aa';
  context.font = '11px Segoe UI';
  context.fillText(points[0].timestamp, 4, height - 4);
  context.fillText(points[points.length - 1].timestamp, width - 80, height - 4);
}

async function runBacktest() {
  try {
    $('run-backtest').disabled = true;
    setStatus($('run-status'), '正在启动独立 Worker…');
    const payload = buildBacktestPayload();
    const job = await api('/api/backtests', {method: 'POST', body: JSON.stringify(payload)});
    state.jobId = job.job_id;
    $('result-id').textContent = `任务 ${job.job_id}`;
    await pollJob(job.job_id);
  } catch (error) {
    setStatus($('run-status'), error.message, 'error');
  } finally {
    $('run-backtest').disabled = false;
  }
}

async function pollJob(id) {
  for (let index = 0; index < 7200; index += 1) {
    const job = await api(`/api/backtests/${id}`);
    if (job.status === 'completed') {
      const report = await api(`/api/backtests/${id}/report`);
      renderReport(report);
      setStatus($('run-status'), '回测完成 · 报告已保存');
      return;
    }
    if (job.status === 'failed') throw new Error(job.error || '回测失败');
    setStatus($('run-status'), `Worker ${job.status} · ${index + 1}s`);
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error('回测超时，请查看任务日志');
}

function buildBacktestPayload() {
  const mode = $('universe-mode').value;
  const selectedSymbols = [...$('selected-symbols').selectedOptions].map((option) => option.value);
  if (!state.selectedStrategy) throw new Error('请先从策略库选择策略。');
  if (!state.stockUniverse.length) throw new Error('数据中心没有已下载股票，请先下载数据。');
  if (mode === 'selected' && !selectedSymbols.length) throw new Error('请至少选择一只数据中心股票。');
  return {
    strategy_name: state.selectedStrategy,
    universe_mode: mode,
    selected_symbols: selectedSymbols,
    sample_size: Number($('sample-size').value),
    start: $('start').value,
    end: $('end').value,
    interval: $('interval').value,
    initial_capital: Number($('capital').value),
    commission_rate: Number($('commission').value),
    min_commission: Number($('min-commission').value),
    stamp_duty_rate: Number($('stamp').value),
    slippage_rate: Number($('slippage').value),
    lot_size: 100,
    t_plus_one: true,
    benchmark_symbol: $('benchmark').value || null,
  };
}

async function saveStrategy() {
  try {
    const name = $('strategy-name').value.trim();
    if (!name) throw new Error('请填写策略名称。');
    await api('/api/strategies', {method: 'POST', body: JSON.stringify({name, description: $('strategy-description-input').value.trim(), execution_mode: $('strategy-execution-mode').value, code: $('strategy-code').value})});
    $('editor-status').textContent = '已保存到策略库';
    state.libraryStrategy = null;
    await loadStrategies();
    const item = state.strategies.find((strategy) => strategy.name === name);
    if (item) openStrategyEditor(item);
  } catch (error) {
    $('editor-status').textContent = error.message;
  }
}

async function importStrategy() {
  const file = $('strategy-file').files[0];
  if (!file) return;
  try {
    const body = new FormData();
    body.append('file', file);
    const response = await fetch('/api/strategies/import', {method: 'POST', body});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '导入失败');
    await loadStrategies();
    const item = state.strategies.find((strategy) => strategy.name === data.name);
    if (item) openStrategyEditor(item);
  } catch (error) {
    $('editor-status').textContent = error.message;
  }
}

function newStrategy() {
  openStrategyEditor({
    name: '',
    description: '',
    execution_mode: 'per_symbol',
    code: `from app.strategy import Strategy, Order\n\nclass MyStrategy(Strategy):\n    def on_day(self, context, timestamp, current_bars):\n        # 在这里根据股票池行情返回买卖订单\n        return []\n\ndef create_strategy():\n    return MyStrategy()\n`,
    editable: true,
    type: 'user',
  }, true);
  $('strategy-name').focus();
}

async function deleteStrategy() {
  const item = state.libraryStrategy;
  if (!item?.editable) return;
  if (!window.confirm(`确认删除用户策略“${item.name}”？此操作会移除策略文件。`)) return;
  try {
    await api(`/api/strategies/${encodeURIComponent(item.name)}`, {method: 'DELETE'});
    state.libraryStrategy = null;
    await loadStrategies();
    $('editor-status').textContent = '策略已删除';
  } catch (error) {
    $('editor-status').textContent = error.message;
  }
}

async function fetchData() {
  const symbols = [...new Set($('data-symbols').value.split(/[,，;；\s]+/).map((value) => value.trim()).filter(Boolean))];
  if (!symbols.length) {
    setStatus($('data-status'), '请至少输入一个标的代码。', 'error');
    return;
  }
  try {
    $('fetch-data').disabled = true;
    setStatus($('data-status'), `正在下载 ${symbols.length} 个标的并计算统计指标…`);
    const data = await api('/api/data/fetch', {method: 'POST', body: JSON.stringify({symbols, start: $('data-start').value, end: $('data-end').value, interval: $('data-interval').value, source: $('data-source').value, allow_demo_fallback: true})});
    const warnings = (data.results || []).filter((item) => item.warning);
    const readable = (data.results || []).map((item) => `${item.name}（${item.symbol}）${item.rows.toLocaleString('zh-CN')} 条`).join('；');
    const message = warnings.length ? `${readable}。其中 ${warnings.length} 个标的已明确标记为演示回退数据。` : `下载完成：${readable}`;
    setStatus($('data-status'), message, warnings.length ? '' : 'success');
    const first = data.results?.[0];
    await loadCache(first ? {symbol: first.symbol, interval: first.interval} : null);
  } catch (error) {
    setStatus($('data-status'), error.message, 'error');
  } finally {
    $('fetch-data').disabled = false;
  }
}

async function loadJobs() {
  const jobs = await api('/api/backtests');
  $('job-list').innerHTML = jobs.length ? jobs.map(renderJobRow).join('') : '<div class="empty-state">暂无任务</div>';
  $('job-list').querySelectorAll('[data-job]').forEach((button) => {
    button.onclick = async () => {
      const report = await api(`/api/backtests/${button.dataset.job}/report`);
      state.jobId = button.dataset.job;
      showSection('workbench');
      $('result-id').textContent = `任务 ${state.jobId}`;
      renderReport(report);
    };
  });
}

async function loadSchedules() {
  const rows = await api('/api/schedules');
  $('schedule-list').innerHTML = rows.length ? rows.map((row) => `<div class="schedule-item"><b>${row.name}</b><span>每 ${row.interval_minutes} 分钟 · 下次 ${row.next_run}</span></div>`).join('') : '<p class="hint">尚未创建定时任务</p>';
}

async function createSchedule() {
  try {
    await api('/api/schedules', {method: 'POST', body: JSON.stringify({name: $('schedule-name').value, interval_minutes: Number($('schedule-interval').value), payload: buildBacktestPayload()})});
    await loadSchedules();
  } catch (error) {
    alert(error.message);
  }
}

function showSection(name) {
  document.querySelectorAll('.section').forEach((section) => section.classList.toggle('active', section.id === `section-${name}`));
  document.querySelectorAll('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.section === name));
  $('page-title').textContent = {workbench: '策略工作台', data: '市场数据中心', strategies: '策略库', jobs: '任务与报告'}[name] || '策略工作台';
  if (name === 'data' && state.selectedDataDetail) setTimeout(renderDataChart, 40);
}

async function refreshAll() {
  try {
    const [health, config] = await Promise.all([api('/api/health'), api('/api/config')]);
    $('health-text').textContent = health.status === 'ok' ? '服务正常' : '检查失败';
    if (!state.sourceInitialized) {
      const preferredSource = config.default_source || 'akshare';
      $('data-source').value = preferredSource;
      $('source-label').textContent = sourceLabel(preferredSource);
      state.sourceInitialized = true;
    }
    await Promise.all([loadStrategies(), loadCache(), loadUniverse(), loadJobs(), loadSchedules()]);
  } catch (error) {
    $('health-text').textContent = '服务不可用';
    console.error(error);
  }
}

document.querySelectorAll('.nav-item').forEach((item) => { item.onclick = () => showSection(item.dataset.section); });
document.querySelectorAll('[data-symbol-preset]').forEach((button) => { button.onclick = () => { $('data-symbols').value = button.dataset.symbolPreset; }; });
$('run-backtest').onclick = runBacktest;
$('new-strategy').onclick = newStrategy;
$('save-strategy').onclick = saveStrategy;
$('delete-strategy').onclick = deleteStrategy;
$('import-strategy').onclick = () => $('strategy-file').click();
$('strategy-file').onchange = importStrategy;
$('strategy-select').onchange = () => { selectStrategy($('strategy-select').value); syncUniverseControls(); };
$('universe-mode').onchange = syncUniverseControls;
$('sample-size').onchange = syncUniverseControls;
$('selected-symbols').onchange = syncUniverseControls;
$('interval').onchange = loadUniverse;
$('open-strategy-library').onclick = () => showSection('strategies');
$('fetch-data').onclick = fetchData;
$('refresh-all').onclick = refreshAll;
$('refresh-cache').onclick = () => loadCache();
$('refresh-jobs').onclick = loadJobs;
$('create-schedule').onclick = createSchedule;
$('dataset-search').oninput = renderCache;
$('dataset-kind-filter').onchange = renderCache;
$('data-source').onchange = () => {
  const selectedSource = $('data-source').value;
  $('source-label').textContent = sourceLabel(selectedSource);
  if (selectedSource === 'tushare' && $('data-interval').value !== '1d') {
    $('data-interval').value = '1d';
    setStatus($('data-status'), 'TuShare 当前接入股票、ETF 和指数日线，已自动切换为日线。');
  }
};
$('data-chart-tabs').querySelectorAll('[data-chart-view]').forEach((button) => {
  button.onclick = () => {
    state.dataChartView = button.dataset.chartView;
    $('data-chart-tabs').querySelectorAll('[data-chart-view]').forEach((item) => item.classList.toggle('active', item === button));
    renderDataChart();
  };
});
$('download-data-csv').onclick = () => {
  if (state.selectedDataset) window.location.href = `/api/data/${encodeURIComponent(state.selectedDataset.symbol)}/${encodeURIComponent(state.selectedDataset.interval)}/download?format=csv`;
};
$('download-data-json').onclick = () => {
  if (state.selectedDataset) window.location.href = `/api/data/${encodeURIComponent(state.selectedDataset.symbol)}/${encodeURIComponent(state.selectedDataset.interval)}/download?format=json`;
};
$('download-report').onclick = () => { if (state.jobId) window.open(`/api/backtests/${state.jobId}/report.html`, '_blank'); };
window.addEventListener('resize', () => {
  if (state.report) drawChart(state.report.equity_curve || []);
  if (state.report?.execution_mode === 'per_symbol' && window.Plotly) Plotly.Plots.resize($('return-distribution'));
  if (state.selectedDataDetail && window.Plotly && $('section-data').classList.contains('active')) Plotly.Plots.resize($('data-chart'));
});

dateDefaults();
refreshAll();

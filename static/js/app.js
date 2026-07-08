// API 计数管理系统前端逻辑

// ==================== 通用请求封装 ====================
async function api(url, options = {}) {
    options.headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
    const resp = await fetch(url, options);
    let data = null;
    try { data = await resp.json(); } catch (e) { data = {}; }
    if (resp.status === 401 && url !== '/api/auth/login') {
        // 未登录，回到登录页
        showLogin();
        throw new Error('未登录');
    }
    if (!resp.ok) {
        throw new Error(data.error || '请求失败');
    }
    return data;
}

function toast(msg, type = '') {
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.className = 'toast show ' + type;
    setTimeout(() => { t.className = 'toast ' + type; }, 2500);
}

// ==================== 登录 ====================
async function doLogin() {
    const username = document.getElementById('loginUsername').value.trim();
    const password = document.getElementById('loginPassword').value;
    const errEl = document.getElementById('loginError');
    errEl.textContent = '';
    if (!username || !password) {
        errEl.textContent = '请输入用户名和密码';
        return;
    }
    try {
        await api('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({ username, password })
        });
        showMain(username);
    } catch (e) {
        errEl.textContent = e.message;
    }
}

async function doLogout() {
    await api('/api/auth/logout', { method: 'POST' });
    showLogin();
}

function showLogin() {
    document.getElementById('loginPage').style.display = 'flex';
    document.getElementById('mainPage').style.display = 'none';
    document.getElementById('loginPassword').value = '';
}

function showMain(username) {
    document.getElementById('loginPage').style.display = 'none';
    document.getElementById('mainPage').style.display = 'block';
    document.getElementById('currentUser').textContent = '👤 ' + username;
    loadEndpoints();
}

// 启动时检查登录状态
(async function init() {
    try {
        const me = await api('/api/auth/me');
        showMain(me.username);
    } catch (e) {
        showLogin();
    }
})();

// ==================== 标签切换 ====================
function switchTab(name, el) {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    el.classList.add('active');
    document.querySelectorAll('.tab-content').forEach(c => c.style.display = 'none');
    document.getElementById('tab-' + name).style.display = 'block';
    if (name === 'endpoints') loadEndpoints();
    if (name === 'keys') loadKeys();
    if (name === 'records') loadStats();
}

// ==================== 接口管理 ====================
let endpointsCache = [];

async function loadEndpoints() {
    const list = await api('/api/endpoints');
    endpointsCache = list;
    const tbody = document.getElementById('endpointTable');
    tbody.innerHTML = list.map(e => {
        const pc = (e.params || []).length;
        const dyn = (e.params || []).filter(p => p.source === 'dynamic').length;
        return `
        <tr>
            <td>${e.id}</td>
            <td>${escapeHtml(e.name)}</td>
            <td><span class="badge badge-${e.method.toLowerCase()}">${e.method}</span></td>
            <td class="key-text">${escapeHtml(e.url)}</td>
            <td>${pc} 个参数（${dyn} 动态）</td>
            <td><span class="badge ${e.enabled ? 'badge-on' : 'badge-off'}">${e.enabled ? '启用' : '禁用'}</span></td>
            <td class="action-links">
                <a onclick='showEndpointForm(${JSON.stringify(e)})'>编辑</a>
                ${e.quota_query_url ? `<a onclick="queryEndpointQuota(${e.id})">查询数量</a>` : ''}
                <a onclick="toggleEndpoint(${e.id})">${e.enabled ? '禁用' : '启用'}</a>
                <a class="danger" onclick="deleteEndpoint(${e.id})">删除</a>
            </td>
        </tr>`;
    }).join('') || '<tr><td colspan="7" style="text-align:center;color:#999;">暂无接口</td></tr>';
}

// 当前编辑中的参数列表
let editingParams = [];

function showEndpointForm(ep) {
    const isEdit = !!ep;
    editingParams = isEdit && ep.params ? JSON.parse(JSON.stringify(ep.params)) : [];
    openModal(isEdit ? '编辑接口' : '新增接口', `
        <div class="form-group"><label>接口名称</label><input id="epName" value="${isEdit ? escapeHtml(ep.name) : ''}"></div>
        <div class="form-group"><label>目标 URL</label><input id="epUrl" value="${isEdit ? escapeHtml(ep.url) : ''}" placeholder="https://..."></div>
        <div class="form-group"><label>请求方法</label>
            <select id="epMethod">
                <option value="GET" ${isEdit && ep.method === 'GET' ? 'selected' : ''}>GET</option>
                <option value="POST" ${isEdit && ep.method === 'POST' ? 'selected' : ''}>POST</option>
            </select>
        </div>
        <div class="form-group"><label>描述</label><input id="epDesc" value="${isEdit ? escapeHtml(ep.description || '') : ''}"></div>
        <div class="form-group"><label>超时时间（秒，留空或0用默认10秒）</label><input id="epTimeout" type="number" value="${isEdit && ep.timeout ? ep.timeout : ''}" placeholder="10"></div>
        <div class="form-group"><label>过滤响应字段（每行一个，支持点号嵌套，如 request_info，客户看不到这些字段）</label><textarea id="epStripFields" rows="2" placeholder="request_info">${isEdit && ep.strip_fields ? escapeHtml(ep.strip_fields.join('\n')) : ''}</textarea></div>
        <div class="form-group"><label>字段重命名（每行一个，格式 <b>第三方原字段名=自定义新字段名</b>，返回给客户时自动替换，所有层级生效）</label><textarea id="epRenameFields" rows="3" placeholder="sale_price=price&#10;item_title=name">${isEdit && ep.rename_fields ? escapeHtml(Object.entries(ep.rename_fields).map(([k,v]) => k + '=' + v).join('\n')) : ''}</textarea></div>
        <div class="form-group"><label>剩余数量查询 URL（管理端点击「查询数量」时请求此地址，返回第三方 JSON，可留空）</label><input id="epQuotaQueryUrl" value="${isEdit && ep.quota_query_url ? escapeHtml(ep.quota_query_url) : ''}" placeholder="https://..."></div>
        <div class="form-group">
            <label>参数配置</label>
            <div id="paramList"></div>
            <button class="btn btn-sm" style="margin-top:8px;" onclick="addParam()">+ 添加参数</button>
        </div>
        <div class="form-group" style="border-top:1px solid #eee;padding-top:12px;">
            <label>成功判断规则（决定是否扣次数）</label>
            ${renderSuccessRule(isEdit ? (ep.success_rule || {}) : {})}
        </div>
        <button class="btn btn-primary btn-block" onclick="saveEndpoint(${isEdit ? ep.id : 'null'})">保存</button>
    `);
    renderParams();
}

function renderSuccessRule(rule) {
    rule = rule || {};
    const expectVal = rule.expect != null
        ? (Array.isArray(rule.expect) ? rule.expect.join(',') : rule.expect)
        : '';
    return `
        <label style="font-size:13px;color:#666;display:flex;align-items:center;gap:6px;margin-bottom:12px;">
            <input type="checkbox" id="srRequireJson" ${rule.require_json ? 'checked' : ''} style="width:auto;margin:0;">
            <span>响应必须是合法JSON（否则不算成功、不扣次数）</span>
        </label>
        <div style="display:grid;grid-template-columns:1fr 90px 1fr;gap:8px;">
            <div>
                <div style="font-size:12px;color:#888;margin-bottom:4px;">字段名</div>
                <input id="srField" placeholder="如 code" value="${escapeHtml(rule.field || '')}" style="width:100%;padding:8px;border:1px solid #ddd;border-radius:4px;box-sizing:border-box;">
            </div>
            <div>
                <div style="font-size:12px;color:#888;margin-bottom:4px;">比较</div>
                <select id="srOp" onchange="toggleMultiBox()" style="width:100%;padding:8px;border:1px solid #ddd;border-radius:4px;box-sizing:border-box;">
                    <option value="eq" ${rule.op === 'eq' ? 'selected' : ''}>等于</option>
                    <option value="ne" ${rule.op === 'ne' ? 'selected' : ''}>不等于</option>
                    <option value="in" ${rule.op === 'in' ? 'selected' : ''}>属于</option>
                    <option value="not_in" ${rule.op === 'not_in' ? 'selected' : ''}>不属于(排除多个)</option>
                    <option value="not_empty" ${rule.op === 'not_empty' ? 'selected' : ''}>非空(有数据)</option>
                    <option value="empty" ${rule.op === 'empty' ? 'selected' : ''}>为空</option>
                </select>
            </div>
            <div>
                <div style="font-size:12px;color:#888;margin-bottom:4px;">期望值</div>
                <input id="srExpect" placeholder="如 200" value="${escapeHtml(expectVal)}" style="width:100%;padding:8px;border:1px solid #ddd;border-radius:4px;box-sizing:border-box;">
            </div>
        </div>
        <div id="srMultiBox" style="margin-top:8px;display:${(rule.op === 'in' || rule.op === 'not_in') ? 'block' : 'none'};">
            <div style="font-size:12px;color:#888;margin-bottom:4px;">多个值（每行一个，用于"属于/不属于"，值本身含逗号也没关系）</div>
            <textarea id="srExpectMulti" rows="3" placeholder="每行一个值，例如：&#10;不支持解析&#10;该id正在解析中,请5s后再试" style="width:100%;padding:8px;border:1px solid #ddd;border-radius:4px;box-sizing:border-box;font-size:13px;">${escapeHtml(Array.isArray(rule.expect) ? rule.expect.join('\n') : '')}</textarea>
        </div>
        <p style="font-size:12px;color:#999;margin-top:8px;line-height:1.5;">
            字段留空则只看 HTTP 状态码（2xx 即成功）。<br>
            例：字段 code 等于 200，表示接口返回 {"code":200} 才算成功、才扣次数。<br>
            "属于/不属于"多个值时，请在下方多行框里每行填一个（避免值里含逗号被拆错）。
        </p>
    `;
}

function toggleMultiBox() {
    const op = document.getElementById('srOp').value;
    const box = document.getElementById('srMultiBox');
    const single = document.getElementById('srExpect');
    if (op === 'in' || op === 'not_in') {
        box.style.display = 'block';
        if (single) single.parentElement.style.display = 'none';  // 隐藏单值输入
    } else {
        box.style.display = 'none';
        if (single) single.parentElement.style.display = 'block';
    }
}

function collectSuccessRule() {
    const requireJson = document.getElementById('srRequireJson').checked;
    const field = document.getElementById('srField').value.trim();
    const op = document.getElementById('srOp').value;
    const expectRaw = document.getElementById('srExpect').value.trim();
    const rule = {};
    if (requireJson) rule.require_json = true;

    if (field && (op === 'not_empty' || op === 'empty')) {
        // 非空/为空不需要期望值
        rule.field = field;
        rule.op = op;
    } else if (field && (op === 'in' || op === 'not_in')) {
        // 属于/不属于：从多行框读，每行一个值（避免值含逗号被拆错）
        const multi = document.getElementById('srExpectMulti').value;
        const list = multi.split('\n').map(s => s.trim()).filter(s => s);
        if (list.length) {
            rule.field = field;
            rule.op = op;
            rule.expect = list;
        }
    } else if (field && expectRaw !== '') {
        // 等于/不等于：单个值
        rule.field = field;
        rule.op = op;
        rule.expect = expectRaw;
    }
    return Object.keys(rule).length ? rule : null;
}

function renderParams() {
    const el = document.getElementById('paramList');
    if (!el) return;
    if (editingParams.length === 0) {
        el.innerHTML = '<p style="color:#999;font-size:13px;">暂无参数，点下方按钮添加</p>';
        return;
    }
    el.innerHTML = editingParams.map((p, i) => `
        <div style="border:1px solid #eee;border-radius:6px;padding:10px;margin-bottom:8px;">
            <div style="display:flex;gap:6px;margin-bottom:6px;">
                <input placeholder="参数名" value="${escapeHtml(p.name || '')}" onchange="updateParam(${i},'name',this.value)" style="flex:2;padding:6px;border:1px solid #ddd;border-radius:4px;">
                <select onchange="updateParam(${i},'location',this.value)" style="flex:1;padding:6px;border:1px solid #ddd;border-radius:4px;">
                    <option value="query" ${p.location==='query'?'selected':''}>query</option>
                    <option value="body" ${p.location==='body'?'selected':''}>body</option>
                    <option value="header" ${p.location==='header'?'selected':''}>header</option>
                </select>
                <select onchange="updateParam(${i},'source',this.value)" style="flex:1;padding:6px;border:1px solid #ddd;border-radius:4px;">
                    <option value="dynamic" ${p.source==='dynamic'?'selected':''}>客户传</option>
                    <option value="fixed" ${p.source==='fixed'?'selected':''}>固定值</option>
                </select>
                <span onclick="removeParam(${i})" style="cursor:pointer;color:#e74c3c;padding:6px;">✕</span>
            </div>
            ${p.source === 'fixed'
                ? `<input placeholder="固定值" value="${escapeHtml(p.value || '')}" onchange="updateParam(${i},'value',this.value)" style="width:100%;padding:6px;border:1px solid #ddd;border-radius:4px;">`
                : `<label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;color:#666;cursor:pointer;"><input type="checkbox" ${p.required?'checked':''} onchange="updateParam(${i},'required',this.checked)" style="width:auto;margin:0;flex:none;"><span>客户必传</span></label>`
            }
        </div>
    `).join('');
}

function addParam() {
    editingParams.push({ name: '', location: 'query', source: 'dynamic', required: false });
    renderParams();
}
function updateParam(i, field, value) {
    editingParams[i][field] = value;
    if (field === 'source') renderParams(); // 切换固定/动态时重绘
}
function removeParam(i) {
    editingParams.splice(i, 1);
    renderParams();
}

// 把「原名=新名」多行文本解析成映射对象 {原名: 新名}
function parseRenameFields(text) {
    const map = {};
    (text || '').split('\n').forEach(line => {
        const idx = line.indexOf('=');
        if (idx > 0) {
            const from = line.slice(0, idx).trim();
            const to = line.slice(idx + 1).trim();
            if (from && to) map[from] = to;
        }
    });
    return map;
}

async function saveEndpoint(id) {
    const body = {
        name: document.getElementById('epName').value.trim(),
        url: document.getElementById('epUrl').value.trim(),
        method: document.getElementById('epMethod').value,
        description: document.getElementById('epDesc').value.trim(),
        params: editingParams,
        success_rule: collectSuccessRule(),
        timeout: parseInt(document.getElementById('epTimeout').value) || 0,
        strip_fields: document.getElementById('epStripFields').value.split('\n').map(s => s.trim()).filter(s => s),
        rename_fields: parseRenameFields(document.getElementById('epRenameFields').value),
        quota_query_url: document.getElementById('epQuotaQueryUrl').value.trim()
    };
    if (!body.name || !body.url) { toast('名称和URL必填', 'error'); return; }
    // 简单校验
    for (const p of editingParams) {
        if (!p.name) { toast('存在未命名的参数', 'error'); return; }
        if (p.source === 'fixed' && (p.value === undefined || p.value === '')) {
            toast(`固定参数 ${p.name} 需填写值`, 'error'); return;
        }
    }
    try {
        if (id) {
            await api('/api/endpoints/' + id, { method: 'PUT', body: JSON.stringify(body) });
        } else {
            await api('/api/endpoints', { method: 'POST', body: JSON.stringify(body) });
        }
        closeModal();
        toast('保存成功', 'success');
        loadEndpoints();
    } catch (e) { toast(e.message, 'error'); }
}

async function deleteEndpoint(id) {
    if (!confirm('确定删除该接口？')) return;
    try {
        await api('/api/endpoints/' + id, { method: 'DELETE' });
        toast('已删除', 'success');
        loadEndpoints();
    } catch (e) { toast(e.message, 'error'); }
}

async function toggleEndpoint(id) {
    try {
        const res = await api('/api/endpoints/' + id + '/toggle', { method: 'POST' });
        toast(res.message, 'success');
        loadEndpoints();
    } catch (e) { toast(e.message, 'error'); }
}

// 查询第三方接口剩余数量，弹出返回的 JSON
async function queryEndpointQuota(id) {
    openModal('查询剩余数量', '<p style="color:#999;">查询中...</p>');
    try {
        const res = await api('/api/endpoints/' + id + '/query-quota');
        const bodyText = typeof res.body === 'string'
            ? res.body
            : JSON.stringify(res.body, null, 2);
        openModal('查询剩余数量', `
            <div style="font-size:14px;line-height:1.6;">
                <p style="margin-bottom:8px;"><b>查询地址：</b></p>
                <div style="background:#f5f5f5;padding:8px;border-radius:4px;font-family:monospace;word-break:break-all;margin-bottom:12px;">${escapeHtml(res.query_url || '')}</div>
                <p style="margin-bottom:8px;"><b>HTTP 状态：</b><span class="badge ${res.success ? 'badge-success' : 'badge-fail'}">${res.status_code}</span></p>
                <p style="margin-bottom:8px;"><b>返回内容：</b></p>
                <pre style="background:#2d2d2d;color:#e0e0e0;padding:12px;border-radius:6px;font-size:12px;overflow-x:auto;white-space:pre-wrap;word-break:break-all;max-height:400px;">${escapeHtml(bodyText)}</pre>
            </div>
        `);
    } catch (e) {
        openModal('查询剩余数量', `<p style="color:#e74c3c;">查询失败：${escapeHtml(e.message)}</p>`);
    }
}

// ==================== Key 管理 ====================
async function loadKeys() {
    const list = await api('/api/keys');
    const tbody = document.getElementById('keyTable');
    tbody.innerHTML = list.map(k => `
        <tr>
            <td>${k.id}</td>
            <td>${escapeHtml(k.name)}</td>
            <td class="key-text">${k.key}</td>
            <td>${k.endpoint ? escapeHtml(k.endpoint.name) : '-'}</td>
            <td><b>${k.remaining}</b></td>
            <td>${k.max_concurrency > 0 ? k.max_concurrency : '不限'}</td>
            <td>${k.total_consumed} / ${k.total_recharged}</td>
            <td><span class="badge ${k.enabled ? 'badge-on' : 'badge-off'}">${k.enabled ? '启用' : '禁用'}</span></td>
            <td class="action-links">
                <a onclick="showRecharge('${k.key}', '${escapeHtml(k.name)}')">充值</a>
                <a onclick="showAdjust('${k.key}', '${escapeHtml(k.name)}')">增减</a>
                <a onclick="showConcurrency('${k.key}', '${escapeHtml(k.name)}', ${k.max_concurrency})">并发</a>
                <a onclick='showRebind(${JSON.stringify(k)})'>换接口</a>
                <a onclick='showKeyTest(${JSON.stringify(k)})'>测试</a>
                <a onclick="showKeyDoc('${k.key}')">对接文档</a>
                <a onclick="toggleKey('${k.key}')">${k.enabled ? '禁用' : '启用'}</a>
                <a class="danger" onclick="deleteKey('${k.key}', '${escapeHtml(k.name)}')">删除</a>
            </td>
        </tr>
    `).join('') || '<tr><td colspan="9" style="text-align:center;color:#999;">暂无 Key</td></tr>';
}

function showKeyForm() {
    if (endpointsCache.length === 0) {
        toast('请先创建接口', 'error');
        return;
    }
    const opts = endpointsCache.filter(e => e.enabled)
        .map(e => `<option value="${e.id}">${escapeHtml(e.name)} (${e.method})</option>`).join('');
    openModal('新增 API Key', `
        <div class="form-group"><label>客户名称</label><input id="keyName" placeholder="如 客户A"></div>
        <div class="form-group"><label>绑定接口</label><select id="keyEndpoint">${opts}</select></div>
        <div class="form-group"><label>初始配额</label><input id="keyQuota" type="number" value="0"></div>
        <div class="form-group"><label>最大并发数（0 表示不限制）</label><input id="keyConc" type="number" value="0"></div>
        <button class="btn btn-primary btn-block" onclick="saveKey()">创建</button>
    `);
}

async function saveKey() {
    const body = {
        name: document.getElementById('keyName').value.trim(),
        endpoint_id: parseInt(document.getElementById('keyEndpoint').value),
        initial_quota: parseInt(document.getElementById('keyQuota').value) || 0,
        max_concurrency: parseInt(document.getElementById('keyConc').value) || 0
    };
    if (!body.name) { toast('客户名称必填', 'error'); return; }
    try {
        const res = await api('/api/keys', { method: 'POST', body: JSON.stringify(body) });
        closeModal();
        loadKeys();
        // 创建成功后直接弹出对接文档
        showKeyDoc(res.key.key);
    } catch (e) { toast(e.message, 'error'); }
}

function showRecharge(key, name) {
    openModal('充值 - ' + name, `
        <div class="form-group"><label>充值次数</label><input id="rcAmount" type="number" value="100"></div>
        <button class="btn btn-success btn-block" onclick="doRecharge('${key}')">确认充值</button>
    `);
}

async function doRecharge(key) {
    const amount = parseInt(document.getElementById('rcAmount').value);
    if (!amount || amount <= 0) { toast('请输入正整数', 'error'); return; }
    try {
        const res = await api('/api/keys/' + key + '/recharge', { method: 'POST', body: JSON.stringify({ amount }) });
        closeModal();
        toast('充值成功，剩余 ' + res.remaining, 'success');
        loadKeys();
    } catch (e) { toast(e.message, 'error'); }
}

function showAdjust(key, name) {
    openModal('增减次数 - ' + name, `
        <div class="form-group"><label>增减量（正数加，负数减）</label><input id="adjDelta" type="number" value="0"></div>
        <button class="btn btn-primary btn-block" onclick="doAdjust('${key}')">确认</button>
    `);
}

async function doAdjust(key) {
    const delta = parseInt(document.getElementById('adjDelta').value);
    if (!delta) { toast('请输入非0整数', 'error'); return; }
    try {
        const res = await api('/api/keys/' + key + '/adjust', { method: 'POST', body: JSON.stringify({ delta }) });
        closeModal();
        toast('调整成功，剩余 ' + res.remaining, 'success');
        loadKeys();
    } catch (e) { toast(e.message, 'error'); }
}

async function showKeyDoc(key) {
    try {
        const doc = await api('/api/keys/' + key + '/doc');
        const paramRows = doc.dynamic_params.length
            ? doc.dynamic_params.map(p =>
                `<tr><td style="padding:4px 8px;font-family:monospace;">${escapeHtml(p.name)}</td>
                 <td style="padding:4px 8px;">${p.required ? '<span style="color:#e74c3c;">必填</span>' : '选填'}</td></tr>`
              ).join('')
            : '<tr><td colspan="2" style="padding:4px 8px;color:#999;">无需传参</td></tr>';

        openModal('客户对接文档 - ' + escapeHtml(doc.customer_name), `
            <div style="font-size:14px;line-height:1.6;">
                <p style="margin-bottom:8px;"><b>接口地址：</b></p>
                <div style="background:#f5f5f5;padding:8px;border-radius:4px;font-family:monospace;word-break:break-all;margin-bottom:12px;">${doc.method} ${doc.call_url}</div>

                <p style="margin-bottom:8px;"><b>你的 API Key：</b></p>
                <div style="background:#f5f5f5;padding:8px;border-radius:4px;font-family:monospace;word-break:break-all;margin-bottom:12px;">${doc.api_key}</div>

                <p style="margin-bottom:8px;"><b>请求头：</b></p>
                <div style="background:#f5f5f5;padding:8px;border-radius:4px;font-family:monospace;font-size:12px;margin-bottom:12px;">X-Api-Key: ${doc.api_key}<br>Content-Type: application/json</div>

                <p style="margin-bottom:8px;"><b>需传参数：</b></p>
                <table style="width:100%;border-collapse:collapse;margin-bottom:12px;font-size:13px;">
                    <thead><tr style="background:#fafafa;"><th style="padding:4px 8px;text-align:left;">参数名</th><th style="padding:4px 8px;text-align:left;">是否必填</th></tr></thead>
                    <tbody>${paramRows}</tbody>
                </table>

                <p style="margin-bottom:8px;"><b>curl 调用示例：</b></p>
                <pre style="background:#2d2d2d;color:#e0e0e0;padding:12px;border-radius:6px;font-size:12px;overflow-x:auto;white-space:pre-wrap;word-break:break-all;">${escapeHtml(doc.curl_example)}</pre>

                <p style="margin:12px 0 8px;"><b>查询剩余次数（不消耗配额）：</b></p>
                <div style="background:#f5f5f5;padding:8px;border-radius:4px;font-family:monospace;word-break:break-all;margin-bottom:8px;">GET ${doc.balance_url || ''}</div>
                <pre style="background:#2d2d2d;color:#e0e0e0;padding:12px;border-radius:6px;font-size:12px;overflow-x:auto;white-space:pre-wrap;word-break:break-all;">${escapeHtml(doc.balance_curl || '')}</pre>
                <p style="font-size:12px;color:#999;margin:4px 0;">返回示例：{"success": true, "remaining": 剩余次数}</p>

                <p style="margin:12px 0 8px;"><b>说明：</b></p>
                <ul style="font-size:13px;color:#666;padding-left:20px;">
                    ${doc.notes.map(n => `<li style="margin-bottom:4px;">${escapeHtml(n)}</li>`).join('')}
                </ul>

                <button class="btn btn-primary btn-block" style="margin-top:12px;" onclick="copyDoc('${key}')">复制 curl 示例</button>
            </div>
        `);
        window._lastDocCurl = doc.curl_example;
    } catch (e) { toast(e.message, 'error'); }
}

function copyDoc() {
    const text = window._lastDocCurl || '';
    if (!text) { toast('没有可复制的内容', 'error'); return; }

    // 优先用现代剪贴板 API（仅 HTTPS / localhost 可用）
    if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(
            () => toast('已复制到剪贴板', 'success'),
            () => fallbackCopy(text)
        );
    } else {
        // HTTP 环境降级：用老式 execCommand 复制
        fallbackCopy(text);
    }
}

// 兼容非 HTTPS 环境的复制方案
function fallbackCopy(text) {
    try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.top = '-9999px';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        if (ok) {
            toast('已复制到剪贴板', 'success');
        } else {
            toast('复制失败，请手动长按选择复制', 'error');
        }
    } catch (e) {
        toast('复制失败，请手动长按选择复制', 'error');
    }
}

function showConcurrency(key, name, current) {
    openModal('设置并发上限 - ' + name, `
        <div class="form-group"><label>最大并发数（0 表示不限制）</label><input id="concValue" type="number" value="${current || 0}"></div>
        <button class="btn btn-primary btn-block" onclick="doConcurrency('${key}')">确认</button>
    `);
}

async function doConcurrency(key) {
    const max_concurrency = parseInt(document.getElementById('concValue').value);
    if (isNaN(max_concurrency) || max_concurrency < 0) { toast('请输入非负整数', 'error'); return; }
    try {
        await api('/api/keys/' + key + '/concurrency', { method: 'POST', body: JSON.stringify({ max_concurrency }) });
        closeModal();
        toast('设置成功', 'success');
        loadKeys();
    } catch (e) { toast(e.message, 'error'); }
}

function showRebind(k) {
    const opts = endpointsCache.filter(e => e.enabled)
        .map(e => `<option value="${e.id}" ${k.endpoint_id === e.id ? 'selected' : ''}>${escapeHtml(e.name)} (${e.method})</option>`).join('');
    openModal('更换绑定接口 - ' + k.name, `
        <div class="form-group"><label>选择接口</label><select id="rbEndpoint">${opts}</select></div>
        <button class="btn btn-primary btn-block" onclick="doRebind('${k.key}')">确认更换</button>
    `);
}

async function doRebind(key) {
    const endpoint_id = parseInt(document.getElementById('rbEndpoint').value);
    try {
        await api('/api/keys/' + key + '/endpoint', { method: 'PUT', body: JSON.stringify({ endpoint_id }) });
        closeModal();
        toast('更换成功', 'success');
        loadKeys();
    } catch (e) { toast(e.message, 'error'); }
}

async function toggleKey(key) {
    try {
        const res = await api('/api/keys/' + key + '/toggle', { method: 'POST' });
        toast(res.message, 'success');
        loadKeys();
    } catch (e) { toast(e.message, 'error'); }
}

// 接口测试：根据 Key 绑定接口的动态参数生成输入框，点测试用该 Key 真实调用一次
function showKeyTest(k) {
    if (!k.endpoint) { toast('该 Key 未绑定接口', 'error'); return; }
    // 从 endpointsCache 拿最新的接口定义（含动态参数），拿不到就用 k.endpoint
    const ep = endpointsCache.find(e => e.id === k.endpoint_id) || k.endpoint;
    const dynParams = (ep.params || []).filter(p => p.source === 'dynamic');

    const paramInputs = dynParams.length
        ? dynParams.map(p => `
            <div class="form-group">
                <label>${escapeHtml(p.name)} ${p.required ? '<span style="color:#e74c3c;">*必填</span>' : '<span style="color:#999;">选填</span>'}</label>
                <input class="test-param" data-name="${escapeHtml(p.name)}" placeholder="请输入 ${escapeHtml(p.name)}">
            </div>`).join('')
        : '<p style="color:#999;font-size:13px;">该接口无需传参，直接点测试即可</p>';

    openModal('接口测试 - ' + escapeHtml(k.name), `
        <div style="font-size:13px;color:#666;margin-bottom:10px;">
            绑定接口：<b>${escapeHtml(ep.name)}</b>（${ep.method}）　剩余次数：<b>${k.remaining}</b>
            <br>⚠️ 测试会真实调用第三方接口，成功的话会扣 1 次配额。
        </div>
        ${paramInputs}
        <button class="btn btn-primary btn-block" onclick="doKeyTest('${k.key}')">发送测试请求</button>
        <div id="testResult" style="margin-top:12px;"></div>
    `);
}

async function doKeyTest(key) {
    // 收集参数
    const params = {};
    document.querySelectorAll('.test-param').forEach(inp => {
        const v = inp.value.trim();
        if (v !== '') params[inp.dataset.name] = v;
    });

    const resultEl = document.getElementById('testResult');
    resultEl.innerHTML = '<p style="color:#999;">请求中...</p>';

    try {
        // 直接调用客户接口 /api/call，用 Header 带 Key（和客户真实调用一致）
        const resp = await fetch('/api/call', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Api-Key': key },
            body: JSON.stringify({ params })
        });
        const data = await resp.json();
        const ok = data.success === true;
        const bodyText = JSON.stringify(data, null, 2);
        resultEl.innerHTML = `
            <p style="margin-bottom:6px;">
                <b>结果：</b><span class="badge ${ok ? 'badge-success' : 'badge-fail'}">${ok ? '成功' : '失败'}</span>
                <span style="color:#666;margin-left:8px;">HTTP ${resp.status}　剩余次数 ${data.remaining != null ? data.remaining : '-'}</span>
            </p>
            <pre style="background:#2d2d2d;color:#e0e0e0;padding:12px;border-radius:6px;font-size:12px;overflow-x:auto;white-space:pre-wrap;word-break:break-all;max-height:360px;">${escapeHtml(bodyText)}</pre>
        `;
        // 刷新列表里的剩余次数
        loadKeys();
    } catch (e) {
        resultEl.innerHTML = `<p style="color:#e74c3c;">请求失败：${escapeHtml(e.message)}</p>`;
    }
}

async function deleteKey(key, name) {
    if (!confirm(`确定删除 Key [${name}]？删除后配额、统计记录都会清空，且不可恢复！`)) return;
    try {
        const res = await api('/api/keys/' + key, { method: 'DELETE' });
        toast(res.message, 'success');
        loadKeys();
    } catch (e) { toast(e.message, 'error'); }
}

// ==================== 调用记录 ====================
let statKeysLoaded = false;

async function loadStats() {
    // 首次加载时填充 Key 下拉
    if (!statKeysLoaded) {
        const keys = await api('/api/keys');
        const sel = document.getElementById('statKeyFilter');
        sel.innerHTML = '<option value="">全部 Key</option>' +
            keys.map(k => `<option value="${k.key}">${escapeHtml(k.name)}</option>`).join('');
        statKeysLoaded = true;
    }

    const apiKey = document.getElementById('statKeyFilter').value;
    const start = document.getElementById('statStart').value;
    const end = document.getElementById('statEnd').value;

    let url = '/api/stats/daily?';
    if (apiKey) url += 'api_key=' + apiKey + '&';
    if (start) url += 'start_date=' + start + '&';
    if (end) url += 'end_date=' + end;

    const list = await api(url);
    const tbody = document.getElementById('statTable');
    tbody.innerHTML = list.map(s => `
        <tr>
            <td><b>${s.stat_date}</b></td>
            <td>${escapeHtml(s.key_name)}</td>
            <td class="key-text">${s.api_key.substring(0, 12)}...</td>
            <td><b>${s.total}</b></td>
            <td><span class="badge badge-success">${s.success}</span></td>
            <td>${s.fail > 0 ? `<span class="badge badge-fail">${s.fail}</span>` : s.fail}</td>
        </tr>
    `).join('') || '<tr><td colspan="6" style="text-align:center;color:#999;">暂无统计数据</td></tr>';
}

// ==================== 修改密码 ====================
function showChangePwd() {
    openModal('修改密码', `
        <div class="form-group"><label>旧密码</label><input id="oldPwd" type="password"></div>
        <div class="form-group"><label>新密码（至少6位）</label><input id="newPwd" type="password"></div>
        <button class="btn btn-primary btn-block" onclick="doChangePwd()">确认修改</button>
    `);
}

async function doChangePwd() {
    const old_password = document.getElementById('oldPwd').value;
    const new_password = document.getElementById('newPwd').value;
    if (!old_password || !new_password) { toast('请填写完整', 'error'); return; }
    try {
        await api('/api/auth/change-password', { method: 'POST', body: JSON.stringify({ old_password, new_password }) });
        closeModal();
        toast('密码修改成功', 'success');
    } catch (e) { toast(e.message, 'error'); }
}

// ==================== 工具 ====================
function openModal(title, html) {
    document.getElementById('modalTitle').textContent = title;
    document.getElementById('modalBody').innerHTML = html;
    document.getElementById('modal').style.display = 'flex';
}
function closeModal() {
    document.getElementById('modal').style.display = 'none';
}
function escapeHtml(str) {
    if (str == null) return '';
    return String(str).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function formatTime(iso) {
    if (!iso) return '-';
    const d = new Date(iso);
    return d.toLocaleString('zh-CN', { hour12: false });
}

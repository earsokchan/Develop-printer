const $ = (id) => document.getElementById(id);
let currentMode = 'usb';
let updateInfo = null;
let logEntryCount = 0;
let labelObjects = [];
let selectedLabelObject = null;

function log(msg, kind = '') {
  const box = $('logBox');
  const line = document.createElement('div');
  line.className = 'line ' + kind;
  const now = new Date().toLocaleTimeString([], { hour12: false });
  const timeEl = document.createElement('span');
  timeEl.className = 'log-time';
  timeEl.textContent = now;
  line.appendChild(timeEl);
  line.appendChild(document.createTextNode(msg));
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;

  logEntryCount += 1;
  $('logCount').textContent = String(logEntryCount);
  $('logLatest').textContent = msg;
}

function clearLog() {
  $('logBox').innerHTML = '';
  logEntryCount = 0;
  $('logCount').textContent = '0';
  $('logLatest').textContent = 'Log cleared';
}

function toast(msg, kind = '') {
  const wrap = $('toasts');
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

function setStatus(text, state = 'ready') {
  $('sideStatus').textContent = text;
  const dot = $('sideStatusDot');
  dot.className = 'status-dot' + (state === 'working' ? ' working' : state === 'error' ? ' error' : '');
}

function labelObjectData() {
  const selected = labelObjects.find(o => o.id === selectedLabelObject);
  if (!selected) return;
  selected.x = Number($('labelObjX').value) || 0;
  selected.y = Number($('labelObjY').value) || 0;
  selected.data = $('labelObjData').value;
  selected.width = Number($('labelObjWidth').value) || 200;
  selected.height = Number($('labelObjHeight').value) || 80;
  selected.scale_x = Number($('labelObjScaleX').value) || 1;
  selected.scale_y = Number($('labelObjScaleY').value) || 1;
  selected.human_readable = $('labelObjHuman').value === '1';
  renderLabelCanvas();
}

function addLabelObject(type) {
  const id = Date.now();
  const obj = { id, type, x: 20, y: 20, data: type === 'text' ? 'TSD Solution' : '1234567890', width: 200, height: 80, scale_x: 2, scale_y: 2, human_readable: true };
  labelObjects.push(obj);
  selectedLabelObject = id;
  renderLabelObjects();
  renderLabelCanvas();
}

function renderLabelObjects() {
  const box = $('labelObjects');
  box.innerHTML = '';
  labelObjects.forEach((o, i) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'label-object' + (o.id === selectedLabelObject ? ' selected' : '');
    btn.textContent = `${i + 1}. ${o.type.toUpperCase()} · ${o.data || o.path || ''}`;
    btn.onclick = () => {
      selectedLabelObject = o.id;
      $('labelObjX').value = o.x;
      $('labelObjY').value = o.y;
      $('labelObjData').value = o.data || '';
      $('labelObjWidth').value = o.width || 200;
      $('labelObjHeight').value = o.height || 80;
      $('labelObjScaleX').value = o.scale_x || 1;
      $('labelObjScaleY').value = o.scale_y || 1;
      $('labelObjHuman').value = o.human_readable ? '1' : '0';
      renderLabelObjects();
    };
    box.appendChild(btn);
  });
}

function renderLabelCanvas() {
  const canvas = $('labelCanvas');
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.fillStyle = '#fff'; ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.strokeStyle = '#94a3b8'; ctx.strokeRect(10,10,canvas.width-20,canvas.height-20);
  labelObjects.forEach(o => {
    const x = 10 + (o.x / 8), y = 10 + (o.y / 8);
    ctx.fillStyle = '#0f172a'; ctx.strokeStyle = '#0f172a';
    if (o.type === 'text') { ctx.font = `${Math.max(10, 10 * (o.scale_y || 1))}px sans-serif`; ctx.fillText(o.data || '', x, y + 20); }
    if (o.type === 'barcode') { ctx.fillRect(x, y, Math.max(40, (o.width || 200)/4), 30); ctx.fillStyle='#fff'; ctx.fillRect(x+5,y+5,Math.max(30,(o.width||200)/4-10),20); }
    if (o.type === 'qr') { ctx.strokeRect(x,y,40,40); ctx.fillRect(x+8,y+8,24,24); }
    if (o.type === 'image') { ctx.strokeRect(x,y,Math.min(100,o.width||100),Math.min(60,o.height||60)); ctx.fillText('IMAGE',x+10,y+30); }
  });
  $('labelPreviewSize').textContent = `${$('labelWidth').value} × ${$('labelHeight').value} mm`;
}

let labelDrag = null;
$('labelCanvas').addEventListener('mousedown', (e) => {
  const rect = $('labelCanvas').getBoundingClientRect();
  const mx = (e.clientX - rect.left) * ($('labelCanvas').width / rect.width);
  const my = (e.clientY - rect.top) * ($('labelCanvas').height / rect.height);
  for (let i = labelObjects.length - 1; i >= 0; i--) {
    const o = labelObjects[i];
    const ox = 10 + o.x / 8, oy = 10 + o.y / 8;
    if (mx >= ox - 5 && mx <= ox + 120 && my >= oy - 5 && my <= oy + 70) {
      selectedLabelObject = o.id;
      labelDrag = { offsetX: mx - ox, offsetY: my - oy };
      renderLabelObjects(); renderLabelCanvas();
      break;
    }
  }
});
$('labelCanvas').addEventListener('mousemove', (e) => {
  if (!labelDrag) return;
  const rect = $('labelCanvas').getBoundingClientRect();
  const mx = (e.clientX - rect.left) * ($('labelCanvas').width / rect.width);
  const my = (e.clientY - rect.top) * ($('labelCanvas').height / rect.height);
  const obj = labelObjects.find(o => o.id === selectedLabelObject);
  if (!obj) return;
  obj.x = Math.max(0, Math.round((mx - labelDrag.offsetX - 10) * 8));
  obj.y = Math.max(0, Math.round((my - labelDrag.offsetY - 10) * 8));
  $('labelObjX').value = obj.x; $('labelObjY').value = obj.y;
  renderLabelCanvas();
});
window.addEventListener('mouseup', () => { labelDrag = null; });

function labelConfig() {
  return {
    connection_type: currentMode,
    network_ip: $('netIp').value,
    network_port: $('netPort').value,
    usb_vendor_id: $('usbVid').value,
    usb_product_id: $('usbPid').value,
    cups_printer_name: $('cupsPrinter').value,
    label_width_mm: $('labelWidth').value,
    label_height_mm: $('labelHeight').value,
    label_gap_mm: $('labelGap').value,
    label_dpi: $('labelDpi').value
  };
}

async function refreshTscDriverStatus(targetId = 'labelTscStatus') {
  try {
    const s = await callApi('get_tsc_driver_status');
    $(targetId).textContent = s.installed
      ? `CUPS raw queue "${s.printer_name}" is installed (${s.device_uri || 'existing queue'}).`
      : 'CUPS raw queue not installed. Use Install TTP-244 Driver for USB/Network setup.';
  } catch (e) {
    $(targetId).textContent = 'Could not check CUPS setup: ' + e.message;
  }
}

async function callApi(name, ...args) {
  if (!window.pywebview || !window.pywebview.api) throw new Error('App bridge not ready');
  const data = await window.pywebview.api[name](...args);
  if (!data || data.ok === false) throw new Error((data && data.error) || 'Request failed');
  return data;
}

function updateModeBadge() {
  let label = currentMode.toUpperCase();
  if (currentMode === 'usb') {
    const port = $('usbPort').value || 'USBxx';
    label = `USB · ${port}`;
  } else if (currentMode === 'network') {
    const ip = $('netIp').value.trim() || 'TCP/IP';
    label = `NET · ${ip}`;
  } else if (currentMode === 'serial') {
    const baud = $('serialBaud').value || '9600';
    label = `SERIAL · ${baud}`;
  } else if (currentMode === 'cups') {
    const queue = $('cupsPrinter').value.trim();
    label = queue ? `CUPS · ${queue}` : 'CUPS';
  }
  $('modeBadgeText').textContent = label;
}

function setMode(mode) {
  currentMode = mode;
  document.querySelectorAll('.seg').forEach(b => b.classList.toggle('selected', b.dataset.mode === mode));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  const panel = $('panel-' + mode);
  if (panel) panel.classList.add('active');

  const titles = {
    usb: ['USB Port Settings', 'Ports appear as USB1, USB2… or USBxx when no USB printer is connected'],
    network: ['Network Settings (TCP/IP)', 'POS-80C LAN and Wi-Fi printers usually listen on port 9100'],
    serial: ['Serial Settings (RS-232)', 'For RS-232 or USB-to-Serial POS-80C connections'],
    cups: ['macOS CUPS Printer', 'Uses a printer configured in System Settings → Printers & Scanners']
  };
  $('panelTitle').textContent = titles[mode][0];
  $('panelSub').textContent = titles[mode][1];
  $('usbDevicePill').style.display = mode === 'usb' ? 'inline-flex' : 'none';
  updateModeBadge();
}

function updateReceiptPreview() {
  const preview = $('receiptPreview');
  const slip = $('paperSlip');
  const widthLabel = $('previewWidthLabel');
  if (!preview || !slip) return;
  preview.textContent = $('receiptText').value || '(Empty receipt)';
  const is58 = $('paperWidth').value === '58';
  slip.classList.toggle('w58', is58);
  if (widthLabel) widthLabel.textContent = is58 ? '58 mm compact roll' : '80 mm thermal roll';
}

function renderUsbPorts(devices, keepPort, keepDeviceId) {
  const select = $('usbPort');
  const prevPort = select.value;
  const prevDeviceId = (select.options[select.selectedIndex] && select.options[select.selectedIndex].dataset.deviceId) || '';
  select.innerHTML = '';
  (devices || []).forEach(d => {
    const opt = document.createElement('option');
    opt.value = d.port;
    opt.dataset.vid = d.vendor_id || '';
    opt.dataset.pid = d.product_id || '';
    opt.dataset.name = d.name || '';
    opt.dataset.deviceId = d.device_id || '';
    opt.dataset.locationId = d.location_id || '';
    const suffix = (d.vendor_id && d.product_id) ? ` (${d.vendor_id}:${d.product_id})` : '';
    opt.textContent = `${d.port} - ${d.name}${suffix}`;
    select.appendChild(opt);
  });
  // Prefer current user selection, then saved config (device id / port).
  const wantDeviceId = prevDeviceId || keepDeviceId || '';
  const wantPort = prevPort || keepPort || '';
  let matched = false;
  if (wantDeviceId) {
    for (const o of select.options) {
      if (o.dataset.deviceId && o.dataset.deviceId === wantDeviceId) { select.value = o.value; matched = true; break; }
    }
  }
  if (!matched && wantPort) {
    for (const o of select.options) {
      if (o.value === wantPort) { select.value = wantPort; matched = true; break; }
    }
  }
  // If nothing matched and there is a real device (not USBxx), prefer USB1
  if (!matched && select.options.length && select.options[0].value !== 'USBxx') {
    select.value = select.options[0].value;
  }
  applyUsbSelection();
}

function applyUsbSelection() {
  const sel = $('usbPort');
  const opt = sel.options[sel.selectedIndex];
  if (!opt) return;
  const hasDevice = opt.value !== 'USBxx';
  $('usbDeviceName').textContent = hasDevice ? (opt.dataset.name || 'USB Device') : 'No USB printer detected';
  $('usbDevicePill').classList.toggle('connected', hasDevice);
  if (opt.dataset.vid) $('usbVid').value = opt.dataset.vid; else if (!hasDevice) $('usbVid').value = '';
  if (opt.dataset.pid) $('usbPid').value = opt.dataset.pid; else if (!hasDevice) $('usbPid').value = '';
  updateModeBadge();
}

function collectConfig() {
  const usbOpt = $('usbPort').options[$('usbPort').selectedIndex];
  return {
    connection_type: currentMode,
    network_ip: $('netIp').value.trim(),
    network_port: parseInt($('netPort').value || '9100', 10),
    usb_port: $('usbPort').value || 'USBxx',
    usb_device_id: (usbOpt && usbOpt.dataset.deviceId) || '',
    usb_vendor_id: $('usbVid').value.trim(),
    usb_product_id: $('usbPid').value.trim(),
    usb_in_ep: $('usbInEp').value.trim() || '0x81',
    usb_out_ep: $('usbOutEp').value.trim() || '0x03',
    serial_port: $('serialPort').value.trim(),
    serial_baudrate: parseInt($('serialBaud').value || '9600', 10),
    cups_printer_name: $('cupsPrinter').value.trim(),
    paper_width_mm: parseInt($('paperWidth').value || '80', 10),
    chars_per_line: parseInt($('charsPerLine').value || '48', 10)
  };
}

function applyConfig(c) {
  $('netIp').value = c.network_ip || '192.168.1.100';
  $('netPort').value = c.network_port || 9100;
  $('usbVid').value = c.usb_vendor_id || '';
  $('usbPid').value = c.usb_product_id || '';
  $('usbInEp').value = c.usb_in_ep || '0x81';
  $('usbOutEp').value = c.usb_out_ep || '0x03';
  $('serialBaud').value = String(c.serial_baudrate || 9600);
  if (c.serial_port) $('serialPort').value = c.serial_port;
  if (c.cups_printer_name) $('cupsPrinter').value = c.cups_printer_name;
  $('paperWidth').value = String(c.paper_width_mm || 80);
  $('charsPerLine').value = c.chars_per_line || 48;
  setMode(c.connection_type || 'usb');
  updateReceiptPreview();
  // store desired device id for refreshPorts to match
  window.__wantUsbDeviceId = c.usb_device_id || '';
  return c.usb_port || 'USBxx';
}

let _lastUsbSignature = '';

function _usbSignature(devices) {
  return (devices || []).map(d => [d.port, d.vendor_id, d.product_id, d.device_id, d.name].join('|')).join('||');
}

async function refreshPorts(opts = {}) {
  const silent = !!opts.silent;
  try {
    const data = await callApi('get_ports');
    const usb = data.usb || [];
    const sig = _usbSignature(usb);
    const changed = sig !== _lastUsbSignature;
    if (changed || !silent) {
      renderUsbPorts(usb, $('usbPort').value, window.__wantUsbDeviceId || '');
      if (changed && _lastUsbSignature !== '') {
        const real = usb.filter(d => d.port !== 'USBxx');
        if (real.length) log(`USB ports updated: ${real.map(d => d.port).join(', ')}`, 'ok');
        else log('USB ports updated: no USB device detected (USBxx)', 'error');
      }
      _lastUsbSignature = sig;
    }
    const prevSerial = $('serialPort').value;
    $('serialPort').innerHTML = '';
    (data.serial || []).forEach(p => {
      const o = document.createElement('option');
      o.value = p;
      o.textContent = p;
      $('serialPort').appendChild(o);
    });
    if (prevSerial && (data.serial || []).includes(prevSerial)) $('serialPort').value = prevSerial;
    else if ((data.serial || []).length) $('serialPort').value = data.serial[0];

    const prevCups = $('cupsPrinter').value;
    $('cupsPrinter').innerHTML = '';
    (data.cups || []).forEach(p => {
      const o = document.createElement('option');
      o.value = p;
      o.textContent = p;
      $('cupsPrinter').appendChild(o);
    });
    if (prevCups && (data.cups || []).includes(prevCups)) $('cupsPrinter').value = prevCups;
    else if ((data.cups || []).length) $('cupsPrinter').value = data.cups[0];

    updateModeBadge();
  } catch (e) {
    if (!silent) log('Port refresh error: ' + e.message, 'error');
  }
}

async function runAction(action, extra = {}, triggerBtn = null) {
  setStatus('Working…', 'working');
  if (triggerBtn) triggerBtn.disabled = true;
  try {
    const data = await callApi('run_action', { action, config: collectConfig(), ...extra });
    log(data.message || 'Done', 'ok');
    toast(data.message || 'Done', 'ok');
    setStatus('Ready', 'ready');
  } catch (e) {
    log(action + ': ' + e.message, 'error');
    toast(e.message, 'error');
    setStatus('Error', 'error');
  } finally {
    if (triggerBtn) triggerBtn.disabled = false;
  }
}

// Navigation
document.querySelectorAll('.nav').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.nav').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    const view = btn.dataset.view;
    document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + view));
    const titles = {
      setup: ['Printer Setup', 'Configure how your Mac connects to the POS-80C printer'],
      driver: ['Driver Installer', 'Install the POS 80C macOS CUPS driver, PPD, and backend'],
      'tsc-setup': ['TSC Label Setup', 'Install a native macOS CUPS raw queue for TSC TTP-244'],
      print: ['Print & Test', 'Run quick actions, preview receipts, and print custom text or images'],
      label: ['TSC Label Designer', 'Create and print TTP-244 TSPL labels with text, barcode, QR, and image objects'],
      updates: ['Updates', 'Check for new versions and view app information']
    };
    $('viewTitle').textContent = titles[view][0];
    $('viewSub').textContent = titles[view][1];
    if (view === 'driver') refreshDriverStatus();
    if (view === 'print') updateReceiptPreview();
    if (view === 'label') renderLabelCanvas();
    if (view === 'label') refreshTscDriverStatus();
    if (view === 'tsc-setup') refreshTscDriverStatus('labelTscStatusSetup');
  });
});

// External links (open in default macOS browser)
document.querySelectorAll('[data-external]').forEach(link => {
  link.addEventListener('click', async (e) => {
    e.preventDefault();
    const url = link.dataset.external;
    if (window.pywebview && window.pywebview.api && window.pywebview.api.open_url) {
      try { await callApi('open_url', url); return; } catch (_) {}
    }
    window.open(url, '_blank', 'noopener');
  });
});

// Log dock toggle & clear
$('logToggle').addEventListener('click', (e) => {
  if (e.target.closest('#logClear')) return;
  $('logDock').classList.toggle('collapsed');
});
$('logClear').addEventListener('click', (e) => {
  e.stopPropagation();
  clearLog();
});

// Mode & Inputs
document.querySelectorAll('.seg').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
$('usbPort').addEventListener('change', applyUsbSelection);
$('netIp').addEventListener('input', updateModeBadge);
$('serialBaud').addEventListener('change', updateModeBadge);
$('cupsPrinter').addEventListener('change', updateModeBadge);
$('refreshUsb').addEventListener('click', refreshPorts);
$('refreshSerial').addEventListener('click', refreshPorts);
$('refreshCups').addEventListener('click', refreshPorts);

$('receiptText').addEventListener('input', updateReceiptPreview);
$('paperWidth').addEventListener('change', () => {
  if ($('paperWidth').value === '58' && $('charsPerLine').value === '48') $('charsPerLine').value = '32';
  else if ($('paperWidth').value === '80' && $('charsPerLine').value === '32') $('charsPerLine').value = '48';
  updateReceiptPreview();
});

// Actions
$('saveConfig').addEventListener('click', async () => {
  try {
    const data = await callApi('save_config', collectConfig());
    log(data.message, 'ok');
    toast(data.message, 'ok');
    updateModeBadge();
  } catch (e) {
    log(e.message, 'error');
    toast(e.message, 'error');
  }
});
$('testConnection').addEventListener('click', (e) => runAction('connect', {}, e.currentTarget));
$('printTest').addEventListener('click', (e) => runAction('test_page', {}, e.currentTarget));
$('cutPaper').addEventListener('click', (e) => runAction('cut', {}, e.currentTarget));
$('openDrawer').addEventListener('click', (e) => runAction('drawer', {}, e.currentTarget));
$('sendPrint').addEventListener('click', (e) => runAction('print_text', {
  text: $('receiptText').value,
  cut: $('cutAfter').checked,
  open_drawer: $('drawerAfter').checked
}, e.currentTarget));
$('printImage').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  try {
    const data = await callApi('pick_image');
    if (data.path) await runAction('print_image', { image_path: data.path, cut: $('cutAfter').checked }, btn);
  } catch (err) {
    log('Image: ' + err.message, 'error');
    toast(err.message, 'error');
  }
});
$('openFolder').addEventListener('click', async () => {
  try { await callApi('open_folder'); } catch (e) { toast(e.message, 'error'); }
});

$('labelAddText').addEventListener('click', () => addLabelObject('text'));
$('labelAddBarcode').addEventListener('click', () => addLabelObject('barcode'));
$('labelAddQr').addEventListener('click', () => addLabelObject('qr'));
$('labelAddImage').addEventListener('click', async () => {
  try {
    const data = await callApi('pick_image');
    if (!data.path) return;
    addLabelObject('image');
    const obj = labelObjects.find(o => o.id === selectedLabelObject);
    obj.path = data.path; obj.data = data.path;
    renderLabelObjects(); renderLabelCanvas();
  } catch (e) { toast(e.message, 'error'); }
});
['labelObjX','labelObjY','labelObjData','labelObjWidth','labelObjHeight','labelObjScaleX','labelObjScaleY','labelObjHuman'].forEach(id => $(id).addEventListener('input', labelObjectData));
['labelWidth','labelHeight','labelGap','labelDpi'].forEach(id => $(id).addEventListener('input', renderLabelCanvas));
$('labelPrint').addEventListener('click', async () => {
  try {
    const data = await callApi('run_label_action', { action: 'print_label', config: labelConfig(), objects: labelObjects });
    log(data.message, 'ok'); toast(data.message, 'ok');
  } catch (e) { log(e.message, 'error'); toast(e.message, 'error'); }
});
$('labelPreview').addEventListener('click', async () => {
  try {
    const data = await callApi('run_label_action', { action: 'preview_label', config: labelConfig(), objects: labelObjects });
    log('TSPL preview generated (' + data.message.length + ' bytes)', 'ok');
    toast('TSPL preview generated.', 'ok');
  } catch (e) { toast(e.message, 'error'); }
});
$('installTscDriver').addEventListener('click', async () => {
  try {
    const data = await callApi('install_tsc_driver', labelConfig());
    log(data.message, 'ok'); toast(data.message, 'ok');
    await refreshTscDriverStatus();
  } catch (e) {
    log(e.message, 'error'); toast(e.message, 'error');
  }
});
$('installTscDriverSetup').addEventListener('click', async () => {
  try {
    const data = await callApi('install_tsc_driver', labelConfig());
    log(data.message, 'ok'); toast(data.message, 'ok');
    await refreshTscDriverStatus('labelTscStatusSetup');
  } catch (e) {
    log(e.message, 'error'); toast(e.message, 'error');
  }
});
$('openTscSystemPrinters').addEventListener('click', async () => {
  try { await callApi('open_system_printers'); } catch (e) { toast(e.message, 'error'); }
});

// Driver Installer
function setStat(id, value, ok) {
  const el = $(id);
  el.textContent = value;
  el.className = 'stat-value' + (ok === true ? ' ok' : ok === false ? ' no' : '');
}

function setDriverBanner(s) {
  const banner = $('driverBanner');
  const title = $('driverBannerTitle');
  const sub = $('driverBannerSub');
  const ico = $('driverBannerIco');
  const count = [s.installed, s.ppd_installed, s.filter_installed, s.backend_installed].filter(Boolean).length;

  if (count === 4 && s.using_legacy_backend) {
    banner.className = 'driver-banner partial';
    title.textContent = 'Driver Update Recommended';
    sub.textContent = 'Click Install Driver to upgrade to the universal raster filter and native macOS USB backend.';
    ico.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>';
  } else if (count === 4) {
    banner.className = 'driver-banner ok';
    title.textContent = 'Driver Installed & Ready';
    sub.textContent = `Queue "${s.display_name || s.printer_name || 'POS 80C'}" (${s.printer_name || 'POS_80C'}) is active and ready for macOS apps.`;
    ico.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>';
  } else if (count > 0) {
    banner.className = 'driver-banner partial';
    title.textContent = `Partially Installed (${count}/4 components)`;
    sub.textContent = 'Click Install Driver to repair missing macOS printer components.';
    ico.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>';
  } else {
    banner.className = 'driver-banner missing';
    title.textContent = 'Driver Not Installed';
    sub.textContent = 'Click Install Driver below to register POS 80C in macOS Printers & Scanners.';
    ico.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>';
  }
}

async function refreshDriverStatus() {
  try {
    const s = await callApi('get_driver_status');
    setStat('statInstalled', s.installed ? 'Installed' : 'Not installed', s.installed);
    setStat('statUri', s.device_uri || '—');
    $('statUri').className = 'stat-value mono';
    setStat('statPpd', s.ppd_installed ? 'Installed' : 'Missing', s.ppd_installed);
    setStat('statFilter', s.filter_installed ? 'Installed' : 'Missing', s.filter_installed);
    setStat('statBackend', s.backend_installed ? 'Installed' : 'Missing', s.backend_installed);
    setDriverBanner(s);

    const list = $('cupsList');
    list.innerHTML = '';
    s.cups_printers.forEach(name => {
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.textContent = name;
      list.appendChild(chip);
    });
    if (!s.cups_printers.length) {
      list.innerHTML = '<span class="hint">No CUPS printers found on this Mac.</span>';
    }
  } catch (e) {
    log('Driver status: ' + e.message, 'error');
  }
}

$('refreshDriver').addEventListener('click', refreshDriverStatus);
$('openSystemPrinters').addEventListener('click', async () => {
  try { await callApi('open_system_printers'); } catch (e) { toast(e.message, 'error'); }
});
$('installDriver').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  setStatus('Installing driver…', 'working');
  try {
    const data = await callApi('install_driver', collectConfig());
    log(data.message, 'ok');
    toast(data.message, 'ok');
    setStatus('Ready', 'ready');
  } catch (err) {
    log('Install driver: ' + err.message, 'error');
    toast(err.message, 'error');
    setStatus('Error', 'error');
  } finally {
    await refreshDriverStatus();
    btn.disabled = false;
  }
});
$('uninstallDriver').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  setStatus('Uninstalling…', 'working');
  try {
    const data = await callApi('uninstall_driver');
    log(data.message, 'ok');
    toast(data.message, 'ok');
    setStatus('Ready', 'ready');
  } catch (err) {
    log('Uninstall driver: ' + err.message, 'error');
    toast(err.message, 'error');
    setStatus('Error', 'error');
  } finally {
    await refreshDriverStatus();
    btn.disabled = false;
  }
});

// Updates
function showUpdateModal(info) {
  updateInfo = info;
  $('modalCurrent').textContent = 'v' + (info.current_version || '—');
  $('modalLatest').textContent = 'v' + (info.latest_version || '—');
  $('modalNotes').textContent = info.notes || info.release_name || 'A new version of POS 80C is available.';
  $('updateStatusText').textContent = '';
  $('updateProgress').classList.remove('show');
  $('updateModal').classList.add('show');
  $('updateDot').classList.add('show');
}

async function doUpdate() {
  if (!updateInfo || !updateInfo.download_url) {
    try {
      const fresh = await callApi('check_update');
      applyUpdateInfo(fresh, true);
    } catch (_) {}
  }
  if (!updateInfo || !updateInfo.download_url) {
    toast('No DMG download available in this release.', 'error');
    return;
  }
  $('updateNow').disabled = true;
  $('updateLater').disabled = true;
  $('updateNowBtn').disabled = true;
  $('updateProgress').classList.add('show');
  $('updateStatusText').textContent = 'Downloading and installing update…';
  setStatus('Updating…', 'working');
  try {
    const data = await callApi('apply_update', updateInfo.download_url);
    log(data.message, 'ok');
    toast(data.message, 'ok');
    $('updateStatusText').textContent = 'Closing old version and opening new version…';
    setStatus('Restarting…', 'working');
  } catch (e) {
    log('Update: ' + e.message, 'error');
    toast(e.message, 'error');
    $('updateStatusText').textContent = e.message;
    $('updateNow').disabled = false;
    $('updateLater').disabled = false;
    $('updateNowBtn').disabled = false;
    $('updateProgress').classList.remove('show');
    setStatus('Error', 'error');
  }
}

let lastUpdateCheckAt = 0;
let updateCheckInFlight = false;
const AUTO_CHECK_INTERVAL_MS = 30 * 60 * 1000;
const FOCUS_CHECK_COOLDOWN_MS = 5 * 60 * 1000;

function setUpdateChip(label, kind = 'neutral') {
  const chip = $('updateStateChip');
  if (!chip) return;
  chip.textContent = label;
  chip.className = 'state-chip ' + kind;
}

function applyUpdateInfo(info, silent) {
  updateInfo = info;
  const cur = info.current_version || '—';
  const latest = info.latest_version || info.current_version || '—';
  $('currentVersion').textContent = cur;
  $('latestVersion').textContent = latest;
  $('latestVersion').className = 'ver-num' + (info.update_available ? ' highlight' : info.latest_version ? '' : ' muted');

  const noteText = info.notes || info.error || '';
  if (noteText) {
    $('updateNotes').textContent = noteText;
    $('updateNotesWrap').style.display = 'block';
  } else {
    $('updateNotesWrap').style.display = 'none';
  }

  $('updateNowBtn').style.display = info.update_available ? '' : 'none';
  if (info.update_available) {
    setUpdateChip('Update available', 'update');
    $('updateDot').classList.add('show');
    const alreadyOpen = $('updateModal').classList.contains('show');
    const dismissed = sessionStorage.getItem('pos80c_dismissed_' + info.latest_version);
    if (!alreadyOpen && (!silent || !dismissed)) showUpdateModal(info);
  } else if (info.error) {
    setUpdateChip('Check failed', 'error');
    $('updateDot').classList.remove('show');
  } else {
    setUpdateChip('Up to date', 'ok');
    $('updateDot').classList.remove('show');
    if (!silent) toast('POS 80C is up to date (' + cur + ').', 'ok');
  }
}

async function checkForUpdates(silent = false) {
  if (updateCheckInFlight) return;
  updateCheckInFlight = true;
  lastUpdateCheckAt = Date.now();
  if (!silent) setUpdateChip('Checking…', 'neutral');
  try {
    const info = await callApi('check_update');
    applyUpdateInfo(info, silent);
    if (info.error && !silent) toast(info.error, 'error');
    if (info.update_available) log('New version available: ' + info.latest_version, 'ok');
  } catch (e) {
    setUpdateChip('Check failed', 'error');
    if (!silent) toast(e.message, 'error');
  } finally {
    updateCheckInFlight = false;
  }
}

$('checkUpdates').addEventListener('click', () => checkForUpdates(false));
$('updateNowBtn').addEventListener('click', doUpdate);
$('updateNow').addEventListener('click', doUpdate);
$('updateLater').addEventListener('click', () => {
  if (updateInfo) sessionStorage.setItem('pos80c_dismissed_' + updateInfo.latest_version, '1');
  $('updateModal').classList.remove('show');
});
$('saveUpdateRepo').addEventListener('click', async () => {
  try {
    const data = await callApi('set_update_repo', $('updateRepo').value.trim());
    toast('Update repository saved: ' + data.repo, 'ok');
    checkForUpdates(false);
  } catch (e) {
    toast(e.message, 'error');
  }
});

async function init() {
  try {
    const data = await callApi('get_config');
    const keep = applyConfig(data.config);
    $('updateRepo').value = data.config.update_repo || 'earsokchan/Develop-printer';
    await refreshPorts({ silent: false });
    // Re-apply saved port/device after first real port scan
    if (window.__wantUsbDeviceId || (keep && keep !== 'USBxx')) {
      renderUsbPortsFromCurrent(keep, window.__wantUsbDeviceId || '');
    }
    applyUsbSelection();

    const ver = await callApi('get_version');
    const vText = ver.version || '1.0.8';
    $('currentVersion').textContent = vText;
    $('sidebarVersion').textContent = 'v' + vText;
    $('aboutVersion').textContent = 'v' + vText;
    if (ver.repo) $('updateRepo').value = ver.repo;

    updateReceiptPreview();
    log('POS 80C v' + vText + ' ready. Select a USB port and save configuration.', 'ok');
    checkForUpdates(true);
    setInterval(() => checkForUpdates(true), AUTO_CHECK_INTERVAL_MS);
    // Real-time USB port monitoring (offline). Polling keeps UI accurate when devices are plugged/unplugged.
    setInterval(() => refreshPorts({ silent: true }), 2000);
    window.addEventListener('focus', () => {
      refreshPorts({ silent: true });
      if (Date.now() - lastUpdateCheckAt >= FOCUS_CHECK_COOLDOWN_MS) checkForUpdates(true);
    });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) refreshPorts({ silent: true });
    });
  } catch (e) {
    log('Init error: ' + e.message, 'error');
  }
}

function renderUsbPortsFromCurrent(keepPort, keepDeviceId) {
  const sel = $('usbPort');
  const devices = Array.from(sel.options).map(o => ({
    port: o.value,
    name: o.dataset.name || '',
    vendor_id: o.dataset.vid || '',
    product_id: o.dataset.pid || '',
    device_id: o.dataset.deviceId || '',
    location_id: o.dataset.locationId || '',
  }));
  renderUsbPorts(devices, keepPort, keepDeviceId);
}

updateReceiptPreview();
if (window.pywebview && window.pywebview.api) {
  init();
} else {
  window.addEventListener('pywebviewready', init);
}

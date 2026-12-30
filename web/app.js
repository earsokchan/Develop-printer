const $ = (id) => document.getElementById(id);
let currentMode = 'usb';
let updateInfo = null;

function log(msg, kind = '') {
  const box = $('logBox');
  const line = document.createElement('div');
  line.className = 'line ' + kind;
  const now = new Date().toLocaleTimeString();
  line.innerHTML = `<span class="log-time">${now}</span>`;
  line.appendChild(document.createTextNode(msg));
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
}

function toast(msg, kind = '') {
  const wrap = $('toasts');
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

function setStatus(text) { $('sideStatus').textContent = text; }

async function callApi(name, ...args) {
  if (!window.pywebview || !window.pywebview.api) throw new Error('App bridge not ready');
  const data = await window.pywebview.api[name](...args);
  if (!data || data.ok === false) throw new Error((data && data.error) || 'Request failed');
  return data;
}

function setMode(mode) {
  currentMode = mode;
  document.querySelectorAll('.seg').forEach(b => b.classList.toggle('selected', b.dataset.mode === mode));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  $('panel-' + mode).classList.add('active');
  $('modeBadge').textContent = '● ' + mode.toUpperCase();
  const titles = {
    usb: ['USB Port', 'Ports appear as USB1, USB2... or USBxx when no USB printer is connected'],
    network: ['Network Settings (TCP/IP)', 'POS80C LAN / Wi-Fi printers usually listen on port 9100'],
    serial: ['Serial Settings', 'For RS232 or USB-to-Serial POS80C connections'],
    cups: ['macOS CUPS Printer', 'Uses the printer installed in System Settings → Printers & Scanners']
  };
  $('panelTitle').textContent = titles[mode][0];
  $('panelSub').textContent = titles[mode][1];
}

function renderUsbPorts(devices, keepPort) {
  const select = $('usbPort');
  select.innerHTML = '';
  devices.forEach(d => {
    const opt = document.createElement('option');
    opt.value = d.port;
    opt.dataset.vid = d.vendor_id || '';
    opt.dataset.pid = d.product_id || '';
    opt.dataset.name = d.name || '';
    const suffix = (d.vendor_id && d.product_id) ? ` (${d.vendor_id}:${d.product_id})` : '';
    opt.textContent = `${d.port} - ${d.name}${suffix}`;
    select.appendChild(opt);
  });
  if (keepPort) {
    for (const o of select.options) {
      if (o.value === keepPort) { select.value = keepPort; break; }
    }
  }
  applyUsbSelection();
}

function applyUsbSelection() {
  const sel = $('usbPort');
  const opt = sel.options[sel.selectedIndex];
  if (!opt) return;
  $('usbDeviceName').textContent = opt.dataset.name || 'USB Device';
  $('usbDevicePill').classList.toggle('connected', opt.value !== 'USBxx');
  if (opt.dataset.vid) $('usbVid').value = opt.dataset.vid;
  if (opt.dataset.pid) $('usbPid').value = opt.dataset.pid;
}

function collectConfig() {
  return {
    connection_type: currentMode,
    network_ip: $('netIp').value.trim(),
    network_port: parseInt($('netPort').value || '9100', 10),
    usb_port: $('usbPort').value || 'USBxx',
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
  setMode(c.connection_type || 'usb');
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
  return c.usb_port || 'USBxx';
}

async function refreshPorts() {
  try {
    const data = await callApi('get_ports');
    renderUsbPorts(data.usb, $('usbPort').value);
    $('serialPort').innerHTML = '';
    data.serial.forEach(p => {
      const o = document.createElement('option'); o.value = p; o.textContent = p; $('serialPort').appendChild(o);
    });
    if (data.serial.length) $('serialPort').value = data.serial[0];
    $('cupsPrinter').innerHTML = '';
    data.cups.forEach(p => {
      const o = document.createElement('option'); o.value = p; o.textContent = p; $('cupsPrinter').appendChild(o);
    });
    if (data.cups.length) $('cupsPrinter').value = data.cups[0];
  } catch (e) { log('Port refresh error: ' + e.message, 'error'); }
}

async function runAction(action, extra = {}) {
  setStatus('Working...');
  try {
    const data = await callApi('run_action', { action, config: collectConfig(), ...extra });
    log(data.message || 'Done', 'ok');
    toast(data.message || 'Done', 'ok');
    setStatus('Ready');
  } catch (e) {
    log(action + ': ' + e.message, 'error');
    toast(e.message, 'error');
    setStatus('Error');
  }
}

document.querySelectorAll('.nav').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.nav').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    const view = btn.dataset.view;
    document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + view));
    const titles = {
      setup: ['Printer Setup', 'Configure how your Mac connects to the POS-80C printer'],
      driver: ['Install Driver', 'Install the POS 80C macOS printer driver like the Windows EXE'],
      print: ['Print / Test', 'Send test pages, text, images, and drawer/cut commands'],
      updates: ['Updates', 'Check for and install new versions of POS 80C']
    };
    $('viewTitle').textContent = titles[view][0];
    $('viewSub').textContent = titles[view][1];
    if (view === 'driver') refreshDriverStatus();
  });
});

document.querySelectorAll('.seg').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
$('usbPort').addEventListener('change', applyUsbSelection);
$('refreshUsb').addEventListener('click', refreshPorts);
$('refreshSerial').addEventListener('click', refreshPorts);
$('refreshCups').addEventListener('click', refreshPorts);

$('saveConfig').addEventListener('click', async () => {
  try {
    const data = await callApi('save_config', collectConfig());
    log(data.message, 'ok'); toast(data.message, 'ok');
  } catch (e) { log(e.message, 'error'); toast(e.message, 'error'); }
});
$('testConnection').addEventListener('click', () => runAction('connect'));
$('printTest').addEventListener('click', () => runAction('test_page'));
$('cutPaper').addEventListener('click', () => runAction('cut'));
$('openDrawer').addEventListener('click', () => runAction('drawer'));
$('sendPrint').addEventListener('click', () => runAction('print_text', {
  text: $('receiptText').value,
  cut: $('cutAfter').checked,
  open_drawer: $('drawerAfter').checked
}));
$('printImage').addEventListener('click', async () => {
  try {
    const data = await callApi('pick_image');
    if (data.path) await runAction('print_image', { image_path: data.path, cut: $('cutAfter').checked });
  } catch (e) { log('Image: ' + e.message, 'error'); toast(e.message, 'error'); }
});
$('openFolder').addEventListener('click', async () => {
  try { await callApi('open_folder'); } catch (e) { toast(e.message, 'error'); }
});

function setStat(id, value, ok) {
  const el = $(id);
  el.textContent = value;
  el.className = 'stat-value' + (ok === true ? ' ok' : ok === false ? ' no' : '');
}

async function refreshDriverStatus() {
  try {
    const s = await callApi('get_driver_status');
    setStat('statInstalled', s.installed ? 'Installed' : 'Not installed', s.installed);
    setStat('statUri', s.device_uri || '—');
    setStat('statPpd', s.ppd_installed ? 'Installed' : 'Missing', s.ppd_installed);
    setStat('statFilter', s.filter_installed ? 'Installed' : 'Missing', s.filter_installed);
    setStat('statBackend', s.backend_installed ? 'Installed' : 'Missing', s.backend_installed);
    const list = $('cupsList');
    list.innerHTML = '';
    s.cups_printers.forEach(name => {
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.textContent = name;
      list.appendChild(chip);
    });
    if (!s.cups_printers.length) list.innerHTML = '<span class="hint">No CUPS printers found</span>';
  } catch (e) { log('Driver status: ' + e.message, 'error'); }
}

$('refreshDriver').addEventListener('click', refreshDriverStatus);
$('openSystemPrinters').addEventListener('click', async () => {
  try { await callApi('open_system_printers'); } catch (e) { toast(e.message, 'error'); }
});
$('installDriver').addEventListener('click', async () => {
  setStatus('Installing driver...');
  try {
    const data = await callApi('install_driver', collectConfig());
    log(data.message, 'ok'); toast(data.message, 'ok');
    await refreshDriverStatus();
    setStatus('Ready');
  } catch (e) {
    log('Install driver: ' + e.message, 'error'); toast(e.message, 'error');
    setStatus('Error');
  }
});
$('uninstallDriver').addEventListener('click', async () => {
  setStatus('Uninstalling...');
  try {
    const data = await callApi('uninstall_driver');
    log(data.message, 'ok'); toast(data.message, 'ok');
    await refreshDriverStatus();
    setStatus('Ready');
  } catch (e) {
    log('Uninstall driver: ' + e.message, 'error'); toast(e.message, 'error');
    setStatus('Error');
  }
});

function showUpdateModal(info) {
  updateInfo = info;
  $('modalCurrent').textContent = info.current_version;
  $('modalLatest').textContent = info.latest_version;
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
  $('updateProgress').classList.add('show');
  $('updateStatusText').textContent = 'Downloading and installing update...';
  setStatus('Updating...');
  try {
    const data = await callApi('apply_update', updateInfo.download_url);
    log(data.message, 'ok');
    toast(data.message, 'ok');
    $('updateStatusText').textContent = 'Closing old version and opening new version...';
    setStatus('Restarting...');
  } catch (e) {
    log('Update: ' + e.message, 'error');
    toast(e.message, 'error');
    $('updateStatusText').textContent = e.message;
    $('updateNow').disabled = false;
    $('updateLater').disabled = false;
    $('updateProgress').classList.remove('show');
    setStatus('Error');
  }
}

let lastUpdateCheckAt = 0;
let updateCheckInFlight = false;
const AUTO_CHECK_INTERVAL_MS = 30 * 60 * 1000;
const FOCUS_CHECK_COOLDOWN_MS = 5 * 60 * 1000;

function applyUpdateInfo(info, silent) {
  updateInfo = info;
  $('currentVersion').textContent = info.current_version || '—';
  $('latestVersion').textContent = info.latest_version || info.current_version || '—';
  $('updateNotes').textContent = info.notes || info.error || '';
  $('updateNowBtn').style.display = info.update_available ? '' : 'none';
  if (info.update_available) {
    $('updateDot').classList.add('show');
    const alreadyOpen = $('updateModal').classList.contains('show');
    const dismissed = sessionStorage.getItem('pos80c_dismissed_' + info.latest_version);
    if (!alreadyOpen && (!silent || !dismissed)) showUpdateModal(info);
  } else {
    $('updateDot').classList.remove('show');
    if (!silent && !info.error) toast('POS 80C is up to date (' + (info.current_version || '') + ').', 'ok');
  }
}

async function checkForUpdates(silent = false) {
  if (updateCheckInFlight) return;
  updateCheckInFlight = true;
  lastUpdateCheckAt = Date.now();
  try {
    const info = await callApi('check_update');
    applyUpdateInfo(info, silent);
    if (info.error && !silent) toast(info.error, 'error');
    if (info.update_available) log('New version available: ' + info.latest_version, 'ok');
  } catch (e) { if (!silent) toast(e.message, 'error'); }
  finally { updateCheckInFlight = false; }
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
  } catch (e) { toast(e.message, 'error'); }
});

async function init() {
  try {
    const data = await callApi('get_config');
    const keep = applyConfig(data.config);
    $('updateRepo').value = data.config.update_repo || 'earsokchan/Develop-printer';
    await refreshPorts();
    if (keep && keep !== 'USBxx') $('usbPort').value = keep;
    applyUsbSelection();
    const ver = await callApi('get_version');
    $('currentVersion').textContent = ver.version;
    if (ver.repo) $('updateRepo').value = ver.repo;
    log('Ready. USB is default. Select a USB port and click Save Config.', 'ok');
    checkForUpdates(true);
    setInterval(() => checkForUpdates(true), AUTO_CHECK_INTERVAL_MS);
    window.addEventListener('focus', () => {
      if (Date.now() - lastUpdateCheckAt >= FOCUS_CHECK_COOLDOWN_MS) checkForUpdates(true);
    });
  } catch (e) { log('Init error: ' + e.message, 'error'); }
}

if (window.pywebview && window.pywebview.api) {
  init();
} else {
  window.addEventListener('pywebviewready', init);
}

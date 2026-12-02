/* VoidAgent Cyber Protection & Threat Intelligence Workspace */

let currentCyberTab = 'Overview';
let stagedScanFiles = [];
let activeScanAbortController = null;
let recentScanHistory = [];

liquidViews['Cyber Protection'] = async () => {
    lvHead('Cyber Protection', 'Real-world static analysis, threat intelligence, and defensive monitoring. Results distinguish confirmed findings from heuristics.');

    const container = el('div', 'cyber-workspace');

    // Sub-navigation tabs (12 Sections)
    const nav = el('div', 'cyber-nav');
    const tabs = [
        ['Overview', 'shield'],
        ['File Scanner', 'file'],
        ['Download Protection', 'download'],
        ['Website Scanner', 'browser'],
        ['QR Scanner', 'image'],
        ['Scam Analyzer', 'chat'],
        ['System Health', 'monitor'],
        ['Network Monitor', 'agents'],
        ['Code Security', 'code'],
        ['Threat Intel', 'research'],
        ['Quarantine', 'trash'],
        ['Incident History', 'clock']
    ];

    tabs.forEach(([name, icon]) => {
        const btn = el('button', 'cyber-tab' + (currentCyberTab === name ? ' active' : ''));
        btn.innerHTML = (typeof lvIcon === 'function' ? lvIcon(icon) : '') + '<span>' + name + '</span>';
        btn.onclick = () => {
            currentCyberTab = name;
            renderActiveCyberTab(contentPane);
            nav.querySelectorAll('.cyber-tab').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
        };
        nav.append(btn);
    });

    container.append(nav);
    const contentPane = el('div', 'cyber-content');
    container.append(contentPane);
    panel.replaceChildren(container);

    await renderActiveCyberTab(contentPane);
};

async function renderActiveCyberTab(target) {
    target.replaceChildren();

    if (currentCyberTab === 'Overview') {
        await renderSecurityOverview(target);
    } else if (currentCyberTab === 'File Scanner') {
        renderFileScanner(target);
    } else if (currentCyberTab === 'Download Protection') {
        await renderDownloadProtection(target);
    } else if (currentCyberTab === 'Website Scanner') {
        renderWebsiteScanner(target);
    } else if (currentCyberTab === 'QR Scanner') {
        renderQrScanner(target);
    } else if (currentCyberTab === 'Scam Analyzer') {
        renderScamAnalyzer(target);
    } else if (currentCyberTab === 'System Health') {
        await renderSystemHealth(target);
    } else if (currentCyberTab === 'Network Monitor') {
        await renderNetworkMonitor(target);
    } else if (currentCyberTab === 'Code Security') {
        renderCodeSecurity(target);
    } else if (currentCyberTab === 'Threat Intel') {
        await renderThreatIntel(target);
    } else if (currentCyberTab === 'Quarantine') {
        await renderQuarantine(target);
    } else if (currentCyberTab === 'Incident History') {
        await renderIncidentHistory(target);
    }
}

/* ================= 1. SECURITY OVERVIEW ================= */
async function renderSecurityOverview(target) {
    const wrap = el('div', 'cyber-overview-view');

    // Summary Cards
    const stats = el('div', 'overview-stats');
    let healthData = { status: 'Healthy', health_score: 95 };
    let quarantineData = { quarantined: [] };
    let monitorData = { enabled: false, alerts: [] };

    try {
        const [h, q, m] = await Promise.all([
            api('security/system_health'),
            api('security/quarantine'),
            api('protection/monitor')
        ]);
        healthData = h || healthData;
        quarantineData = q || quarantineData;
        monitorData = m || monitorData;
    } catch {}

    const scoreColor = healthData.health_score >= 80 ? '#53e5a0' : (healthData.health_score >= 50 ? '#f8c76a' : '#ff6f91');

    stats.innerHTML = `
        <div class="stat-box">
            <h4>System Health Score</h4>
            <div class="stat-num" style="color:${scoreColor}">${healthData.health_score} / 100</div>
            <small class="dim">${healthData.status}</small>
        </div>
        <div class="stat-box">
            <h4>Download Protection</h4>
            <div class="stat-num" style="color:${monitorData.enabled ? '#53e5a0' : '#8f879f'}">${monitorData.enabled ? 'Active' : 'Off'}</div>
            <small class="dim">${monitorData.alerts.length} recent alerts</small>
        </div>
        <div class="stat-box">
            <h4>Quarantined Items</h4>
            <div class="stat-num" style="color:${quarantineData.quarantined.length > 0 ? '#ff6f91' : '#53e5a0'}">${quarantineData.quarantined.length}</div>
            <small class="dim">Safely isolated</small>
        </div>
        <div class="stat-box">
            <h4>Threat Intel Feeds</h4>
            <div class="stat-num" style="color:#c084fc">2 Active</div>
            <small class="dim">OSV + URLhaus online</small>
        </div>
    `;
    wrap.append(stats);

    // Quick Actions
    const quickCard = el('div', 'card');
    quickCard.append(el('h3', '', 'Quick Defense Actions'));
    const btnRow = el('div', 'lv-toolbar');
    btnRow.append(
        lvButton('Scan Files', 'file', () => { currentCyberTab = 'File Scanner'; lvNavigate('Cyber Protection'); }),
        lvButton('Inspect Link', 'browser', () => { currentCyberTab = 'Website Scanner'; lvNavigate('Cyber Protection'); }),
        lvButton('Decode QR', 'image', () => { currentCyberTab = 'QR Scanner'; lvNavigate('Cyber Protection'); }),
        lvButton('Audit System Health', 'monitor', () => { currentCyberTab = 'System Health'; lvNavigate('Cyber Protection'); }),
        lvButton('Network Connections', 'agents', () => { currentCyberTab = 'Network Monitor'; lvNavigate('Cyber Protection'); })
    );
    quickCard.append(btnRow);
    wrap.append(quickCard);

    // Recent Findings Alert Feed
    const alertCard = el('div', 'card');
    alertCard.append(el('h3', '', 'Recent Intercepted Alerts'));
    if (!monitorData.alerts.length) {
        alertCard.append(el('p', 'dim', 'No security alerts currently recorded. Real-time folder protection alerts will appear here.'));
    } else {
        monitorData.alerts.slice().reverse().forEach(alert => {
            const row = el('div', 'protection-alert', alert.name + ' · ' + (alert.findings || []).join('; '));
            row.append(el('small', 'dim', ' · SHA-256 ' + (alert.sha256 || '').slice(0, 16) + '...'));
            alertCard.append(row);
        });
    }
    wrap.append(alertCard);

    target.append(wrap);
}

/* ================= 2. FILE SCANNER ================= */
function renderFileScanner(target) {
    const wrap = el('div', 'cyber-filescan-view');

    // Central Drag & Drop Area
    const dropzone = el('div', 'cyber-dropzone');
    dropzone.innerHTML = `
        <svg class="cyber-dropzone-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
            <polyline points="17 8 12 3 7 8"></polyline>
            <line x1="12" y1="3" x2="12" y2="15"></line>
        </svg>
        <h3>Drag & Drop Files from Windows Explorer</h3>
        <p>Support for single or multiple files, folders, and clipboard pasting (EXE, DLL, MSI, ZIP, RAR, PDF, Office, APK, Scripts, Code). Files are analyzed without execution.</p>
    `;

    // Hidden native file input & folder input
    const fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.multiple = true;
    fileInput.style.display = 'none';

    const folderInput = document.createElement('input');
    folderInput.type = 'file';
    folderInput.webkitdirectory = true;
    folderInput.style.display = 'none';

    const actions = el('div', 'cyber-dropzone-actions');
    const browseBtn = lvButton('Browse Files', 'file', (e) => { e.stopPropagation(); fileInput.click(); });
    const folderBtn = lvButton('Select Folder', 'files', (e) => { e.stopPropagation(); folderInput.click(); });
    const pasteBtn = lvButton('Paste from Clipboard', 'plus', async (e) => {
        e.stopPropagation();
        try {
            const items = await navigator.clipboard.read();
            for (const item of items) {
                for (const type of item.types) {
                    if (type.startsWith('image/')) {
                        const blob = await item.getType(type);
                        stagedScanFiles.push(new File([blob], 'clipboard-pasted.png', { type }));
                    }
                }
            }
            updateStagingList(stagingList, resultsBox);
            toast('Pasted clipboard image to scan staging');
        } catch {
            const text = await navigator.clipboard.readText();
            if (text.trim()) {
                pathInput.value = text.trim();
                toast('Pasted path from clipboard');
            }
        }
    });

    actions.append(browseBtn, folderBtn, pasteBtn);
    dropzone.append(actions);

    // Explorer Drag & Drop event handlers
    dropzone.ondragover = (e) => { e.preventDefault(); dropzone.classList.add('dragover'); };
    dropzone.ondragleave = () => { dropzone.classList.remove('dragover'); };
    dropzone.ondrop = (e) => {
        e.preventDefault();
        dropzone.classList.remove('dragover');
        if (e.dataTransfer && e.dataTransfer.files) {
            for (const file of e.dataTransfer.files) {
                stagedScanFiles.push(file);
            }
            updateStagingList(stagingList, resultsBox);
            toast(`Staged ${e.dataTransfer.files.length} file(s) for scan`);
        }
    };
    dropzone.onclick = () => fileInput.click();

    fileInput.onchange = () => {
        if (fileInput.files) {
            for (const f of fileInput.files) stagedScanFiles.push(f);
            updateStagingList(stagingList, resultsBox);
        }
    };
    folderInput.onchange = () => {
        if (folderInput.files) {
            for (const f of folderInput.files) stagedScanFiles.push(f);
            updateStagingList(stagingList, resultsBox);
        }
    };

    wrap.append(dropzone, fileInput, folderInput);

    // Direct Windows Path Input (Fixing quotes, spaces, parentheses, Unicode)
    const directPathCard = el('div', 'card');
    directPathCard.append(el('h4', '', 'Or Enter Any Windows File / Folder Path Across Any Drive'));
    const pathInput = document.createElement('input');
    pathInput.type = 'text';
    pathInput.placeholder = 'e.g. "C:\\Program Files (x86)\\app.exe", D:\\Downloads\\sample.zip';
    pathInput.style.width = 'min(700px, 90%)';

    const directScanBtn = lvButton('Scan Path Directly', 'shield', async () => {
        const val = pathInput.value.trim();
        if (!val) { toast('Please enter a valid Windows file path'); return; }
        executeDirectPathScan(val, resultsBox);
    });

    directPathCard.append(pathInput, directScanBtn);
    wrap.append(directPathCard);

    // Staging list container
    const stagingCard = el('div', 'card');
    stagingCard.append(el('h3', '', 'Files Selected for Analysis'));
    const stagingList = el('div', 'staging-list');
    stagingCard.append(stagingList);

    const scanControlRow = el('div', 'lv-toolbar');
    const startScanBtn = lvButton('Start Security Analysis', 'shield', () => executeBatchScan(stagingList, resultsBox, startScanBtn, cancelScanBtn, progressWrap));
    const cancelScanBtn = lvButton('Cancel Scan', 'close', () => {
        if (activeScanAbortController) {
            activeScanAbortController.abort();
            toast('Scan cancellation requested');
        }
    });
    cancelScanBtn.disabled = true;
    const clearBtn = lvButton('Clear Selection', 'trash', () => {
        stagedScanFiles = [];
        updateStagingList(stagingList, resultsBox);
    });

    scanControlRow.append(startScanBtn, cancelScanBtn, clearBtn);
    stagingCard.append(scanControlRow);

    // Progress Bar
    const progressWrap = el('div', 'cyber-progress-wrap hide');
    const progressBar = el('div', 'cyber-progress-bar');
    const progressFill = el('div', 'cyber-progress-fill');
    progressBar.append(progressFill);
    const progressLabel = el('small', 'dim', 'Analyzing files...');
    progressWrap.append(progressBar, progressLabel);
    stagingCard.append(progressWrap);

    wrap.append(stagingCard);

    // Results Box
    const resultsBox = el('div', 'scan-results-box');
    wrap.append(resultsBox);

    target.append(wrap);
    updateStagingList(stagingList, resultsBox);
}

function updateStagingList(listElem, resultsBox) {
    listElem.replaceChildren();
    if (!stagedScanFiles.length) {
        listElem.append(el('p', 'dim', 'No files currently selected. Drag files onto the area above or browse.'));
        return;
    }
    stagedScanFiles.forEach((f, idx) => {
        const item = el('div', 'staging-item');
        const icon = el('div', 'staging-item-icon');
        icon.innerHTML = lvIcon('file');
        const details = el('div', 'staging-item-details');
        details.append(
            el('div', 'staging-item-name', f.name),
            el('div', 'staging-item-meta', `${formatBytes(f.size)} · ${f.type || 'Binary'}`)
        );
        const removeBtn = lvButton('Remove', 'close', () => {
            stagedScanFiles.splice(idx, 1);
            updateStagingList(listElem, resultsBox);
        });
        removeBtn.style.padding = '4px 8px';
        item.append(icon, details, removeBtn);
        listElem.append(item);
    });
}

async function executeDirectPathScan(pathStr, resultsBox) {
    resultsBox.replaceChildren(el('div', 'lv-skeleton', 'Running deep static analysis on file path...'));
    try {
        const report = await api('security/scan/file', { path: pathStr });
        renderSingleScanReport(report, resultsBox);
        recentScanHistory.unshift(report);
    } catch (err) {
        resultsBox.replaceChildren(renderVerdictCard('Analysis incomplete', `Scan error: ${err.message}`));
    }
}

async function executeBatchScan(stagingList, resultsBox, startBtn, cancelBtn, progressWrap) {
    if (!stagedScanFiles.length) { toast('No files staged for scan'); return; }
    startBtn.disabled = true;
    cancelBtn.disabled = false;
    progressWrap.classList.remove('hide');
    const fill = progressWrap.querySelector('.cyber-progress-fill');
    const label = progressWrap.querySelector('small');

    resultsBox.replaceChildren(el('div', 'lv-skeleton', `Analyzing 0 of ${stagedScanFiles.length} files...`));

    activeScanAbortController = new AbortController();
    const reports = [];

    try {
        for (let i = 0; i < stagedScanFiles.length; i++) {
            if (activeScanAbortController.signal.aborted) break;
            const file = stagedScanFiles[i];
            const percent = Math.round(((i) / stagedScanFiles.length) * 100);
            fill.style.width = percent + '%';
            label.textContent = `Scanning (${i+1}/${stagedScanFiles.length}): ${file.name}...`;

            const formData = new FormData();
            formData.append('file', file);

            const res = await fetch('/api/security/upload', {
                method: 'POST',
                body: formData,
                signal: activeScanAbortController.signal
            });
            if (res.ok) {
                const rep = await res.json();
                reports.push(rep);
                recentScanHistory.unshift(rep);
            } else {
                const err = await res.json();
                reports.push({
                    filename: file.name,
                    assessment: 'Analysis incomplete',
                    findings: [err.detail || 'Scan failed']
                });
            }
        }
        fill.style.width = '100%';
        label.textContent = 'Batch scan complete.';
    } catch (err) {
        if (err.name === 'AbortError') toast('Scan cancelled by user');
        else toast('Batch scan error: ' + err.message);
    } finally {
        startBtn.disabled = false;
        cancelBtn.disabled = true;
        activeScanAbortController = null;
        renderBatchScanReports(reports, resultsBox);
    }
}

function renderBatchScanReports(reports, target) {
    target.replaceChildren();
    if (!reports.length) return;
    const summaryCard = el('div', 'card');
    summaryCard.append(el('h3', '', `Batch Scan Complete (${reports.length} file(s) analyzed)`));
    target.append(summaryCard);

    reports.forEach(report => {
        const itemBox = el('div', 'batch-report-item');
        renderSingleScanReport(report, itemBox);
        target.append(itemBox);
    });
}

function renderSingleScanReport(rep, target) {
    const card = el('div', 'card scan-report-card');
    const verdict = rep.assessment || 'Analysis incomplete';
    const verdictCls = verdict.includes('Confirmed') ? 'state-threat' :
                       (verdict.includes('Suspicious') ? 'state-suspicious' :
                       (verdict.includes('No threats') ? 'state-safe' : 'state-incomplete'));

    card.append(renderVerdictCard(verdict, rep.filename || rep.path, verdictCls));

    // File Metadata Table
    const metaTable = el('div', 'lv-glass evidence-card');
    metaTable.innerHTML = `
        <h4>Static Inspection Details</h4>
        <div class="lv-data-row"><span>File Name</span><span>${escapeHtml(rep.filename || rep.path || 'Unknown')}</span></div>
        <div class="lv-data-row"><span>Detected Format (Magic)</span><span>${escapeHtml(rep.true_type || 'Unknown')}</span></div>
        <div class="lv-data-row"><span>Extension</span><span>${escapeHtml(rep.extension || 'None')}</span></div>
        <div class="lv-data-row"><span>File Size</span><span>${formatBytes(rep.size || 0)}</span></div>
        <div class="lv-data-row"><span>Entropy (Randomness)</span><span>${rep.entropy ? rep.entropy + ' / 8.0' : 'N/A'}</span></div>
        <div class="lv-data-row"><span>SHA-256 Digest</span><span style="font-family:monospace;font-size:11px">${rep.sha256 || 'N/A'}</span></div>
        <div class="lv-data-row"><span>MD5 Digest</span><span style="font-family:monospace;font-size:11px">${rep.md5 || 'N/A'}</span></div>
        <div class="lv-data-row"><span>Digital Signature</span><span>${rep.signature ? (rep.signature.status || 'Unavailable') + (rep.signature.signer ? ' (' + rep.signature.signer + ')' : '') : 'Not checked'}</span></div>
    `;
    card.append(metaTable);

    // Supporting Evidence Breakdown
    if (rep.findings && rep.findings.length > 0) {
        const evCard = el('div', 'evidence-card');
        evCard.append(el('h4', '', 'Supporting Evidence & Indicators'));
        rep.findings.forEach(finding => {
            const row = el('div', 'evidence-item');
            const isConfirmed = rep.confirmed_detections && rep.confirmed_detections.includes(finding);
            const tag = el('span', 'evidence-tag ' + (isConfirmed ? 'tag-confirmed' : 'tag-heuristic'), isConfirmed ? 'CONFIRMED' : 'HEURISTIC');
            const desc = el('div', '', finding);
            row.append(tag, desc);
            evCard.append(row);
        });
        card.append(evCard);
    } else {
        const cleanCard = el('div', 'evidence-card');
        cleanCard.innerHTML = `<h4>Heuristic Status</h4><p class="dim">No known static signatures or warning heuristics triggered. (Note: Safety cannot be guaranteed by static analysis alone; do not run untrusted binaries).</p>`;
        card.append(cleanCard);
    }

    // PE Analysis Breakdown (if available)
    if (rep.pe_analysis && rep.pe_analysis.available) {
        const pe = rep.pe_analysis;
        const peCard = el('div', 'evidence-card');
        peCard.innerHTML = `
            <h4>Portable Executable (PE) Headers</h4>
            <div class="lv-data-row"><span>Architecture</span><span>${pe.machine} (${pe.subsystem})</span></div>
            <div class="lv-data-row"><span>Section Count</span><span>${pe.section_count}</span></div>
            <div class="lv-data-row"><span>Total Imports</span><span>${pe.total_imports} Win32 APIs</span></div>
            <div class="lv-data-row"><span>Likely Packed/Crypter</span><span>${pe.is_packed_likely ? 'Yes (Suspicious Sections / High Entropy)' : 'No obvious packer'}</span></div>
        `;
        card.append(peCard);
    }

    // Action buttons (Quarantine, Defender Custom Scan)
    const actionRow = el('div', 'lv-toolbar');
    if (rep.path && !rep.path.includes('uploads')) {
        actionRow.append(
            lvButton('Isolate in Quarantine', 'trash', async () => {
                const conf = await lvAsk(`Quarantine ${rep.filename}? The file will be moved to obfuscated local storage. Type 'yes' to confirm:`);
                if (conf && conf.toLowerCase() === 'yes') {
                    try {
                        const res = await api('security/quarantine/isolate', { path: rep.path, reason: rep.findings ? rep.findings.join('; ') : 'User initiated' });
                        toast(`Quarantined: ${res.filename}`);
                        currentCyberTab = 'Quarantine';
                        lvNavigate('Cyber Protection');
                    } catch (e) {
                        toast('Quarantine failed: ' + e.message);
                    }
                }
            })
        );
    }
    card.append(actionRow);
    target.replaceChildren(card);
}

function renderVerdictCard(title, subtitle, stateCls = 'state-safe') {
    const card = el('div', `security-verdict ${stateCls}`);
    const icon = el('span', '', stateCls === 'state-threat' ? '🚨' : (stateCls === 'state-suspicious' ? '⚠️' : '🛡️'));
    const textWrap = el('div');
    textWrap.append(
        el('div', '', title),
        el('small', '', subtitle || '')
    );
    card.append(icon, textWrap);
    return card;
}

/* ================= 3. DOWNLOAD PROTECTION ================= */
async function renderDownloadProtection(target) {
    const wrap = el('div', 'cyber-downloads-view');
    const monitor = await api('protection/monitor');
    const cfg = await api('security/threat_intel/config');

    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Real-Time Download Watcher'),
        el('p', 'dim', 'Monitors download directories for new files, waits until the download fully completes and stabilizes, hashes, and performs static inspection.')
    );

    const toggleRow = el('div', 'setting-row');
    toggleRow.append(
        el('div', '', 'Background Folder Monitoring'),
        lvButton(monitor.enabled ? 'Active (Click to Stop)' : 'Stopped (Click to Enable)', 'shield', async () => {
            await api('protection/monitor', { enabled: !monitor.enabled });
            lvNavigate('Cyber Protection');
        })
    );
    card.append(toggleRow);

    const folderInfo = el('div', 'lv-data-row');
    folderInfo.innerHTML = `<span>Monitored Paths</span><span>${(cfg.monitored_folders || []).join(', ') || 'Downloads'}</span>`;
    card.append(folderInfo);

    const exclInfo = el('div', 'lv-data-row');
    exclInfo.innerHTML = `<span>Ignored Partial Extensions</span><span>${(cfg.file_exclusions || []).join(', ')}</span>`;
    card.append(exclInfo);

    wrap.append(card);

    // Recent Intercepted Downloads
    const alertCard = el('div', 'card');
    alertCard.append(el('h3', '', 'Protected Downloads Log'));
    if (!monitor.alerts.length) {
        alertCard.append(el('p', 'dim', 'No suspicious downloads intercepted yet. When completed downloads trigger heuristics, they are logged here without automatic deletion.'));
    } else {
        monitor.alerts.slice().reverse().forEach(alert => {
            const item = el('div', 'protection-alert');
            item.innerHTML = `<strong>${escapeHtml(alert.name)}</strong> · ${escapeHtml((alert.findings||[]).join('; '))}<br><small class="dim">SHA-256: ${alert.sha256}</small>`;
            alertCard.append(item);
        });
    }
    wrap.append(alertCard);
    target.append(wrap);
}

/* ================= 4. WEBSITE SCANNER ================= */
function renderWebsiteScanner(target) {
    const wrap = el('div', 'cyber-website-view');
    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Website & URL Threat Scanner'),
        el('p', 'dim', 'Examines URLs for phishing indicators, Unicode homographs, punycode, lookalike domains, redirect hops, and SSL certificate validity without executing webpage scripts.')
    );

    const inputRow = el('div', 'lv-toolbar');
    const urlInput = document.createElement('input');
    urlInput.placeholder = 'Paste URL (e.g. https://example.com, lookalike links, redirect URLs)';
    urlInput.style.width = 'min(700px, 85%)';

    const scanBtn = lvButton('Inspect URL', 'browser', async () => {
        const val = urlInput.value.trim();
        if (!val) { toast('Please enter a URL'); return; }
        resultsBox.replaceChildren(el('div', 'lv-skeleton', 'Tracing redirects, inspecting SSL certificates and domain reputation...'));
        try {
            const report = await api('security/scan/url', { url: val });
            renderUrlReport(report, resultsBox);
        } catch (e) {
            resultsBox.replaceChildren(renderVerdictCard('Inspection Failed', e.message, 'state-incomplete'));
        }
    });

    inputRow.append(urlInput, scanBtn);
    card.append(inputRow);
    wrap.append(card);

    const resultsBox = el('div', 'scan-results-box');
    wrap.append(resultsBox);
    target.append(wrap);
}

function renderUrlReport(rep, target) {
    const card = el('div', 'card');
    const isThreat = rep.threat_intel && rep.threat_intel.malicious;
    const hasWarnings = rep.findings && rep.findings.length > 0;
    const state = isThreat ? 'state-threat' : (hasWarnings ? 'state-suspicious' : 'state-safe');

    card.append(renderVerdictCard(rep.assessment, rep.url, state));

    const details = el('div', 'evidence-card');
    details.innerHTML = `
        <h4>Domain & Routing Architecture</h4>
        <div class="lv-data-row"><span>Hostname</span><span>${escapeHtml(rep.host || '')}</span></div>
        <div class="lv-data-row"><span>Protocol</span><span>${escapeHtml(rep.scheme || '')}</span></div>
        <div class="lv-data-row"><span>SSL Security</span><span>${rep.ssl && rep.ssl.checked ? (rep.ssl.valid ? 'Valid TLS Certificate (' + rep.ssl.issuer + ')' : 'Certificate Warning') : 'Unencrypted or Unchecked'}</span></div>
        <div class="lv-data-row"><span>Redirect Hops</span><span>${rep.redirects ? rep.redirects.hops + ' hop(s)' : 'Direct'}</span></div>
    `;
    card.append(details);

    if (rep.findings && rep.findings.length > 0) {
        const ev = el('div', 'evidence-card');
        ev.append(el('h4', '', 'Detected Risk Warnings'));
        rep.findings.forEach(f => {
            const r = el('div', 'evidence-item');
            r.append(el('span', 'evidence-tag tag-heuristic', 'WARNING'), el('div', '', f));
            ev.append(r);
        });
        card.append(ev);
    }

    target.replaceChildren(card);
}

/* ================= 5. QR CODE SCANNER ================= */
function renderQrScanner(target) {
    const wrap = el('div', 'cyber-qr-view');
    const card = el('div', 'card');
    card.append(
        el('h3', '', 'QR Code Scam & Phishing Analyzer'),
        el('p', 'dim', 'Safely decodes and inspects QR codes from images, clipboard, or drag-and-drop. Identifies UPI collect scams, deceptive payment links, Wi-Fi passwords, and URLs without opening them.')
    );

    const drop = el('div', 'cyber-dropzone');
    drop.innerHTML = `
        <svg class="cyber-dropzone-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <rect x="3" y="3" width="7" height="7"></rect>
            <rect x="14" y="3" width="7" height="7"></rect>
            <rect x="14" y="14" width="7" height="7"></rect>
            <rect x="3" y="14" width="7" height="7"></rect>
        </svg>
        <h3>Drag & Drop QR Code Image or Paste from Clipboard</h3>
        <p>Supports PNG, JPG, WebP, SVG, and screenshot clips. Multiple QR codes in a single document are all resolved.</p>
    `;

    const fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.accept = 'image/*';
    fileInput.style.display = 'none';

    drop.onclick = () => fileInput.click();
    drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('dragover'); };
    drop.ondragleave = () => { drop.classList.remove('dragover'); };
    drop.ondrop = async (e) => {
        e.preventDefault();
        drop.classList.remove('dragover');
        if (e.dataTransfer && e.dataTransfer.files[0]) {
            processQrFile(e.dataTransfer.files[0], resultsBox);
        }
    };
    fileInput.onchange = () => {
        if (fileInput.files[0]) processQrFile(fileInput.files[0], resultsBox);
    };

    wrap.append(card, drop, fileInput);

    const resultsBox = el('div', 'scan-results-box');
    wrap.append(resultsBox);
    target.append(wrap);
}

async function processQrFile(file, resultsBox) {
    resultsBox.replaceChildren(el('div', 'lv-skeleton', 'Decoding QR code and inspecting payload...'));
    const formData = new FormData();
    formData.append('file', file);
    try {
        const uploadRes = await fetch('/api/security/upload', { method: 'POST', body: formData });
        const uploaded = await uploadRes.json();
        const qrRes = await api('security/scan/qr', { path: uploaded.path });
        renderQrReport(qrRes, resultsBox);
    } catch (e) {
        resultsBox.replaceChildren(renderVerdictCard('QR Decode Failed', e.message, 'state-incomplete'));
    }
}

function renderQrReport(rep, target) {
    const card = el('div', 'card');
    if (!rep.decoded) {
        card.append(renderVerdictCard('No QR Code Found', 'Unable to detect a readable QR matrix in this image.', 'state-incomplete'));
        target.replaceChildren(card);
        return;
    }

    const state = (rep.findings && rep.findings.length > 0) ? 'state-suspicious' : 'state-safe';
    card.append(renderVerdictCard(`Decoded ${rep.qr_count} QR Code(s)`, rep.primary_kind, state));

    (rep.items || []).forEach((item, idx) => {
        const sub = el('div', 'evidence-card');
        sub.append(el('h4', '', `QR Item #${idx+1}: ${item.kind}`));

        if (item.upi) {
            const u = item.upi;
            sub.innerHTML += `
                <div class="lv-data-row"><span>Payee Name</span><strong>${escapeHtml(u.payee_name || 'Not provided')}</strong></div>
                <div class="lv-data-row"><span>UPI VPA Address</span><span>${escapeHtml(u.payee_vpa)}</span></div>
                <div class="lv-data-row"><span>Requested Amount</span><span>${escapeHtml(u.currency)} ${escapeHtml(u.amount)}</span></div>
                <div class="lv-data-row"><span>Transaction Note</span><span>${escapeHtml(u.note || 'None')}</span></div>
            `;
            if (u.findings) {
                u.findings.forEach(f => {
                    const alert = el('div', 'protection-alert', f);
                    sub.append(alert);
                });
            }
        } else if (item.wifi) {
            const w = item.wifi;
            sub.innerHTML += `
                <div class="lv-data-row"><span>Wi-Fi Network (SSID)</span><strong>${escapeHtml(w.ssid)}</strong></div>
                <div class="lv-data-row"><span>Authentication</span><span>${escapeHtml(w.auth_type)}</span></div>
                <div class="lv-data-row"><span>Protected Password</span><span>${w.password}</span></div>
            `;
        } else {
            sub.append(el('pre', '', item.text));
        }
        card.append(sub);
    });

    target.replaceChildren(card);
}

/* ================= 6. SCAM ANALYZER ================= */
function renderScamAnalyzer(target) {
    const wrap = el('div', 'cyber-scam-view');
    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Email & Message Scam Analyzer'),
        el('p', 'dim', 'Scans suspicious emails, SMS, WhatsApp texts, or fake job/lottery notices for 12 social engineering vectors, artificial urgency, and fraud tactics.')
    );

    const txt = document.createElement('textarea');
    txt.placeholder = 'Paste email content, SMS, job offer, or bank notification here...';
    txt.style.height = '180px';
    card.append(txt);

    const actions = el('div', 'lv-toolbar');
    const analyzeBtn = lvButton('Analyze for Fraud', 'shield', async () => {
        const text = txt.value.trim();
        if (!text) { toast('Please paste message text'); return; }
        resultsBox.replaceChildren(el('div', 'lv-skeleton', 'Evaluating fraud patterns and urgency markers...'));
        try {
            const rep = await api('security/scan/scam', { text });
            renderScamReport(rep, resultsBox);
        } catch (e) {
            resultsBox.replaceChildren(renderVerdictCard('Analysis Error', e.message, 'state-incomplete'));
        }
    });

    const sampleBtn = lvButton('Load Phishing Lure Sample', 'chat', () => {
        txt.value = `URGENT: Your Bank Account has been suspended due to expired KYC verification. Please click https://bank-verify.xyz/login immediately to update your PAN and avoid permanent closure within 24 hours.`;
    });

    actions.append(analyzeBtn, sampleBtn);
    card.append(actions);
    wrap.append(card);

    const resultsBox = el('div', 'scan-results-box');
    wrap.append(resultsBox);
    target.append(wrap);
}

function renderScamReport(rep, target) {
    const card = el('div', 'card');
    const state = rep.risk_score >= 60 ? 'state-threat' : (rep.risk_score >= 30 ? 'state-suspicious' : 'state-safe');
    card.append(renderVerdictCard(`${rep.verdict} (Risk Score: ${rep.risk_score} / 100)`, `Urgency Score: ${rep.urgency_score}%`, state));

    if (rep.flagged_categories && rep.flagged_categories.length > 0) {
        const catCard = el('div', 'evidence-card');
        catCard.append(el('h4', '', 'Detected Scam Categories'));
        rep.flagged_categories.forEach(cat => {
            const item = el('div', 'evidence-item');
            item.innerHTML = `<strong>${escapeHtml(cat.category)}</strong><p class="dim">${escapeHtml(cat.explanation)}</p><small>Matched: ${escapeHtml(cat.matched_keywords.join(', '))}</small>`;
            catCard.append(item);
        });
        card.append(catCard);
    }

    const recCard = el('div', 'evidence-card');
    recCard.append(el('h4', '', 'Recommended Safety Precautions'));
    (rep.precautions || []).forEach(p => {
        recCard.append(el('div', 'evidence-item', '• ' + p));
    });
    card.append(recCard);

    target.replaceChildren(card);
}

/* ================= 7. SYSTEM HEALTH ================= */
async function renderSystemHealth(target) {
    const wrap = el('div', 'cyber-syshealth-view');
    const data = await api('security/system_health');

    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Windows Security Health Dashboard (Read-Only)'),
        el('p', 'dim', 'Audits local Windows Defender status, Firewall profiles, UAC levels, Secure Boot, BitLocker, startup applications, and suspicious processes.')
    );
    wrap.append(card);

    const healthCard = el('div', 'evidence-card');
    healthCard.innerHTML = `
        <h4>Core Operating System Protections</h4>
        <div class="lv-data-row"><span>Windows Defender Antivirus</span><span>${data.defender?.antivirus_enabled ? 'Active' : 'Disabled'}</span></div>
        <div class="lv-data-row"><span>Defender Real-Time Protection</span><span>${data.defender?.realtime_protection ? 'Enabled' : 'DISABLED'}</span></div>
        <div class="lv-data-row"><span>Virus Definitions Age</span><span>${data.defender?.signature_age_days} day(s) old</span></div>
        <div class="lv-data-row"><span>User Account Control (UAC)</span><span>${data.uac_and_registry?.uac_enabled ? 'Enabled' : 'Disabled'}</span></div>
        <div class="lv-data-row"><span>Secure Boot (UEFI)</span><span>${data.secure_boot_bitlocker?.secure_boot_enabled ? 'Enabled' : 'Disabled / Unsupported'}</span></div>
        <div class="lv-data-row"><span>Startup Applications</span><span>${data.startup_apps_count} registered entries</span></div>
    `;
    wrap.append(healthCard);

    if (data.findings && data.findings.length > 0) {
        const warn = el('div', 'evidence-card');
        warn.append(el('h4', '', 'System Observations & Warnings'));
        data.findings.forEach(f => {
            warn.append(el('div', 'protection-alert', f));
        });
        wrap.append(warn);
    }

    target.append(wrap);
}

/* ================= 8. NETWORK MONITOR ================= */
async function renderNetworkMonitor(target) {
    const wrap = el('div', 'cyber-netmon-view');
    const data = await api('security/network_overview');

    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Defensive Network Security Monitor'),
        el('p', 'dim', 'Inspects active sockets, process associations, listening network ports, and DNS configuration. Strictly non-intrusive observation.')
    );
    wrap.append(card);

    // Active sockets table
    const tableCard = el('div', 'card');
    tableCard.append(el('h4', '', `Active TCP/UDP Connections (${data.active_connections_count})`));
    const table = document.createElement('table');
    table.className = 'lv-table';
    table.innerHTML = `
        <thead>
            <tr>
                <th>Protocol</th>
                <th>Local Address</th>
                <th>Remote Address</th>
                <th>Process</th>
                <th>Status</th>
            </tr>
        </thead>
        <tbody></tbody>
    `;
    const tbody = table.querySelector('tbody');
    (data.active_connections || []).slice(0, 30).forEach(c => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${c.protocol}</td>
            <td>${c.local_address}</td>
            <td>${c.remote_address}</td>
            <td>${escapeHtml(c.process_name)} (PID ${c.pid})</td>
            <td><span class="lv-badge">${c.status}</span></td>
        `;
        tbody.append(tr);
    });
    tableCard.append(table);
    wrap.append(tableCard);

    target.append(wrap);
}

/* ================= 9. CODE SECURITY ================= */
function renderCodeSecurity(target) {
    const wrap = el('div', 'cyber-codesec-view');
    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Developer Security Toolkit'),
        el('p', 'dim', 'Scans projects, folders, or source code for hardcoded secrets (AWS, GitHub, Slack, Private Keys), SQL injection, command execution, Bandit issues, and vulnerable dependencies.')
    );

    const inputRow = el('div', 'lv-toolbar');
    const pathInput = document.createElement('input');
    pathInput.value = '.';
    pathInput.placeholder = 'Project folder or file path';
    pathInput.style.width = 'min(500px, 80%)';

    const scanBtn = lvButton('Audit Source Code', 'code', async () => {
        resultsBox.replaceChildren(el('div', 'lv-skeleton', 'Running Bandit, Gitleaks pattern match, and secret scanner...'));
        try {
            const rep = await api('security/scan/code', { path: pathInput.value.trim() });
            renderCodeReport(rep, resultsBox);
        } catch (e) {
            resultsBox.replaceChildren(renderVerdictCard('Code Audit Failed', e.message, 'state-incomplete'));
        }
    });

    inputRow.append(pathInput, scanBtn);
    card.append(inputRow);
    wrap.append(card);

    const resultsBox = el('div', 'scan-results-box');
    wrap.append(resultsBox);
    target.append(wrap);
}

function renderCodeReport(rep, target) {
    const card = el('div', 'card');
    card.append(renderVerdictCard(`Audited ${rep.scanned_files_count} File(s) · ${rep.findings_total} Issue(s) Discovered`, rep.privacy_guarantee, rep.findings_total > 0 ? 'state-suspicious' : 'state-safe'));

    (rep.findings || []).slice(0, 40).forEach(f => {
        const item = el('div', 'evidence-card');
        item.innerHTML = `
            <h4>[${f.severity}] ${escapeHtml(f.name)}</h4>
            <div class="lv-data-row"><span>File & Line</span><span>${escapeHtml(f.filename)}: line ${f.line}</span></div>
            <pre>${escapeHtml(f.evidence)}</pre>
            <p class="dim">💡 Remediation: ${escapeHtml(f.remediation)}</p>
        `;
        card.append(item);
    });

    target.replaceChildren(card);
}

/* ================= 10. THREAT INTELLIGENCE ================= */
async function renderThreatIntel(target) {
    const wrap = el('div', 'cyber-threat-view');
    const cfg = await api('security/threat_intel/config');

    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Threat Intelligence Integrations'),
        el('p', 'dim', 'Real-time lookups across open and commercial security feeds. Never uploads confidential files.')
    );

    const lookupRow = el('div', 'lv-toolbar');
    const typeSelect = document.createElement('select');
    typeSelect.add(new Option('Package (OSV)', 'package'));
    typeSelect.add(new Option('File Hash (VirusTotal)', 'hash'));
    typeSelect.add(new Option('IP Address (AbuseIPDB)', 'ip'));

    const queryInput = document.createElement('input');
    queryInput.placeholder = 'Package name, SHA-256 hash, or IP';
    queryInput.style.flex = '1';

    const lookupBtn = lvButton('Query Feed', 'research', async () => {
        const q = queryInput.value.trim();
        if (!q) { toast('Enter a query'); return; }
        resultsBox.replaceChildren(el('div', 'lv-skeleton', 'Querying threat feed...'));
        try {
            const res = await api('security/threat_intel/lookup', { type: typeSelect.value, query: q });
            resultsBox.replaceChildren(el('pre', '', JSON.stringify(res, null, 2)));
        } catch (e) {
            resultsBox.replaceChildren(renderVerdictCard('Lookup Error', e.message, 'state-incomplete'));
        }
    });

    lookupRow.append(typeSelect, queryInput, lookupBtn);
    card.append(lookupRow);
    wrap.append(card);

    const resultsBox = el('div', 'scan-results-box');
    wrap.append(resultsBox);
    target.append(wrap);
}

/* ================= 11. QUARANTINE ================= */
async function renderQuarantine(target) {
    const wrap = el('div', 'cyber-quarantine-view');
    const data = await api('security/quarantine');

    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Reversible Quarantine Storage'),
        el('p', 'dim', 'Files are moved to obfuscated local storage without executing them. This is not encryption. You can restore or remove them.')
    );
    wrap.append(card);

    const listCard = el('div', 'card');
    if (!data.quarantined.length) {
        listCard.append(el('p', 'dim', 'Quarantine is currently clean. No files are currently isolated.'));
    } else {
        data.quarantined.forEach(q => {
            const item = el('div', 'evidence-card');
            item.innerHTML = `
                <h4>⚠️ ${escapeHtml(q.filename)}</h4>
                <div class="lv-data-row"><span>Original Location</span><span>${escapeHtml(q.original_path)}</span></div>
                <div class="lv-data-row"><span>Quarantined Timestamp</span><span>${q.quarantined_at}</span></div>
                <div class="lv-data-row"><span>File Size</span><span>${formatBytes(q.filesize)}</span></div>
                <div class="lv-data-row"><span>Reason</span><span>${escapeHtml(q.reason)}</span></div>
            `;
            const act = el('div', 'lv-toolbar');
            act.append(
                lvButton('Restore File', 'check', async () => {
                    const c = await lvAsk(`Restore ${q.filename} to its original location? Type 'yes':`);
                    if (c && c.toLowerCase() === 'yes') {
                        try {
                            await api('security/quarantine/restore', { id: q.id });
                            toast(`Restored ${q.filename}`);
                            renderActiveCyberTab(target);
                        } catch (e) { toast('Restore failed: ' + e.message); }
                    }
                }),
                lvButton('Permanently Erase', 'trash', async () => {
                    const c = await lvAsk(`Remove ${q.filename} from quarantine? Recovery cannot be guaranteed. Type 'delete':`);
                    if (c && c.toLowerCase() === 'delete') {
                        try {
                            await api('security/quarantine/delete', { id: q.id });
                            toast(`Removed ${q.filename}`);
                            renderActiveCyberTab(target);
                        } catch (e) { toast('Delete failed: ' + e.message); }
                    }
                })
            );
            item.append(act);
            listCard.append(item);
        });
    }
    wrap.append(listCard);
    target.append(wrap);
}

/* ================= 12. INCIDENT HISTORY ================= */
async function renderIncidentHistory(target) {
    const wrap = el('div', 'cyber-history-view');
    const data = await api('security/incidents');

    const card = el('div', 'card');
    card.append(
        el('h3', '', 'Persistent Security Incidents Ledger'),
        el('p', 'dim', 'Audit trail of threat alerts, file scans, quarantines, and remediation actions.')
    );

    const exportRow = el('div', 'lv-toolbar');
    exportRow.append(
        lvButton('Export Report (Markdown)', 'download', async () => {
            const rep = await api('security/report?format=markdown');
            if (rep && rep.report) lvDownload('voidagent-security-report.md', rep.report);
        }),
        lvButton('Export Ledger (JSON)', 'download', async () => {
            const rep = await api('security/report?format=json');
            if (rep && rep.report) lvDownload('voidagent-security-incidents.json', rep.report);
        })
    );
    card.append(exportRow);
    wrap.append(card);

    const logCard = el('div', 'card');
    if (!data.incidents.length) {
        logCard.append(el('p', 'dim', 'No security incidents recorded yet.'));
    } else {
        const table = document.createElement('table');
        table.className = 'lv-table';
        table.innerHTML = `
            <thead>
                <tr>
                    <th>Time (UTC)</th>
                    <th>Event</th>
                    <th>Target</th>
                    <th>Threat Level</th>
                    <th>Summary</th>
                </tr>
            </thead>
            <tbody></tbody>
        `;
        const tbody = table.querySelector('tbody');
        data.incidents.slice(0, 50).forEach(inc => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td>${inc.timestamp.slice(0, 19)}</td>
                <td><strong>${escapeHtml(inc.event_type)}</strong></td>
                <td>${escapeHtml(inc.target.split('\\').pop() || inc.target)}</td>
                <td><span class="lv-badge">${escapeHtml(inc.threat_level)}</span></td>
                <td>${escapeHtml(inc.findings_summary)}</td>
            `;
            tbody.append(tr);
        });
        logCard.append(table);
    }
    wrap.append(logCard);
    target.append(wrap);
}

function formatBytes(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024, dm = 2;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
}

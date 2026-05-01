"""Dashboard route — renders the web UI as a self-contained HTML page."""

from __future__ import annotations

from fastapi.responses import HTMLResponse

from terrafinops import __version__

_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>TerraFinOps Intelligence</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    :root {
      --bg: #0f1117;
      --surface: #1a1d27;
      --surface2: #232636;
      --border: #2d3044;
      --text: #e8eaf0;
      --text-muted: #8891a4;
      --primary: #6c8fff;
      --success: #4ade80;
      --warning: #fbbf24;
      --danger: #f87171;
      --info: #60a5fa;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { background: var(--bg); color: var(--text); font-family: 'Segoe UI', system-ui, sans-serif; min-height: 100vh; }

    /* Header */
    header { background: var(--surface); border-bottom: 1px solid var(--border); padding: 16px 32px; display: flex; align-items: center; gap: 12px; }
    .logo { font-size: 22px; font-weight: 700; color: var(--primary); }
    .logo span { color: var(--success); }
    .badge { background: var(--primary); color: white; font-size: 11px; padding: 2px 8px; border-radius: 12px; font-weight: 600; margin-left: auto; }
    .lang-btn { background: var(--surface2); color: var(--text-muted); border: 1px solid var(--border); font-size: 12px; font-weight: 700; padding: 4px 12px; border-radius: 20px; cursor: pointer; letter-spacing: 0.05em; transition: all 0.2s; }
    .lang-btn:hover { border-color: var(--primary); color: var(--primary); }

    /* Layout */
    main { max-width: 1200px; margin: 0 auto; padding: 32px 24px; }

    /* Upload area */
    .upload-card { background: var(--surface); border: 2px dashed var(--border); border-radius: 12px; padding: 32px; text-align: center; margin-bottom: 32px; transition: border-color 0.2s; }
    .upload-card:hover, .upload-card.dragover { border-color: var(--primary); }
    .upload-card h2 { margin-bottom: 8px; font-size: 18px; }
    .upload-card p { color: var(--text-muted); font-size: 14px; margin-bottom: 20px; }
    textarea { width: 100%; background: var(--surface2); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: 'Courier New', monospace; font-size: 13px; resize: vertical; min-height: 180px; outline: none; }
    textarea:focus { border-color: var(--primary); }
    .btn { background: var(--primary); color: white; border: none; padding: 10px 24px; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; transition: opacity 0.2s; }
    .btn:hover { opacity: 0.85; }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text); }
    .btn-outline:hover { border-color: var(--primary); color: var(--primary); opacity: 1; }
    .row-btns { display: flex; gap: 10px; justify-content: center; margin-top: 16px; }

    /* Tabs */
    .tabs { display: flex; gap: 0; margin-bottom: 20px; border-bottom: 1px solid var(--border); }
    .tab-btn { background: none; border: none; color: var(--text-muted); font-size: 14px; font-weight: 600; padding: 10px 20px; cursor: pointer; border-bottom: 2px solid transparent; transition: all 0.2s; margin-bottom: -1px; }
    .tab-btn.active { color: var(--primary); border-bottom-color: var(--primary); }
    .tab-btn:hover:not(.active) { color: var(--text); }
    .tab-pane { display: none; }
    .tab-pane.active { display: block; }

    /* Drop zone */
    .drop-zone { border: 2px dashed var(--border); border-radius: 10px; padding: 40px 20px; text-align: center; cursor: pointer; transition: all 0.2s; background: var(--surface2); }
    .drop-zone:hover, .drop-zone.dragover { border-color: var(--primary); background: rgba(108,143,255,0.05); }
    .drop-zone-icon { font-size: 40px; margin-bottom: 12px; }
    .drop-zone-title { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
    .drop-zone-sub { font-size: 13px; color: var(--text-muted); margin-bottom: 16px; }
    .drop-zone-hint { font-size: 11px; color: var(--text-muted); margin-top: 12px; }
    .file-list { margin-top: 16px; text-align: left; max-height: 160px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); }
    .file-item { display: flex; align-items: center; gap: 8px; padding: 8px 12px; border-bottom: 1px solid var(--border); font-size: 13px; }
    .file-item:last-child { border-bottom: none; }
    .file-item-name { flex: 1; font-family: monospace; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .file-item-size { color: var(--text-muted); font-size: 11px; white-space: nowrap; }
    .file-count-badge { display: inline-block; background: rgba(108,143,255,0.2); color: var(--primary); font-size: 12px; font-weight: 700; padding: 2px 10px; border-radius: 20px; margin-left: 8px; }
    input[type="file"] { display: none; }

    /* Options row */
    .options-row { display: flex; gap: 16px; justify-content: center; margin-top: 12px; flex-wrap: wrap; }
    .option-toggle { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text-muted); cursor: pointer; }
    .option-toggle input { accent-color: var(--primary); cursor: pointer; }

    /* Loading */
    .spinner { display: none; width: 20px; height: 20px; border: 3px solid rgba(108,143,255,0.3); border-top-color: var(--primary); border-radius: 50%; animation: spin 0.8s linear infinite; margin: 0 auto; }
    @keyframes spin { to { transform: rotate(360deg); } }

    /* Results */
    #results { display: none; }
    .section-title { font-size: 16px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; margin: 32px 0 16px; }

    /* KPI cards */
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 16px; }
    .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; }
    .kpi-label { font-size: 12px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 8px; }
    .kpi-value { font-size: 28px; font-weight: 700; }
    .kpi-value.green { color: var(--success); }
    .kpi-value.yellow { color: var(--warning); }
    .kpi-value.red { color: var(--danger); }
    .kpi-value.blue { color: var(--info); }
    .kpi-sub { font-size: 12px; color: var(--text-muted); margin-top: 4px; }
    .policy-pass { color: var(--success); font-size: 13px; font-weight: 600; }
    .policy-fail { color: var(--danger); font-size: 13px; font-weight: 600; }

    /* Extra KPI row (carbon + accuracy) */
    .kpi-extra { display: none; }
    .kpi-extra.visible { display: grid; }

    /* Charts */
    .charts-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 32px; }
    .chart-card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; }
    .chart-card h3 { font-size: 14px; color: var(--text-muted); margin-bottom: 16px; }
    canvas { max-height: 280px; }
    @media (max-width: 700px) { .charts-grid { grid-template-columns: 1fr; } }

    /* Accuracy bar */
    .accuracy-pill { display: inline-block; padding: 3px 12px; border-radius: 20px; font-size: 12px; font-weight: 700; text-transform: uppercase; }
    .accuracy-excellent { background: rgba(74,222,128,0.2); color: var(--success); }
    .accuracy-good { background: rgba(96,165,250,0.2); color: var(--info); }
    .accuracy-fair { background: rgba(251,191,36,0.2); color: var(--warning); }
    .accuracy-poor { background: rgba(248,113,113,0.2); color: var(--danger); }

    /* Carbon badge */
    .carbon-badge { display: flex; align-items: center; gap: 8px; font-size: 13px; }

    /* Findings table */
    .findings-table { width: 100%; border-collapse: collapse; font-size: 14px; }
    .findings-table th { background: var(--surface2); color: var(--text-muted); font-weight: 600; padding: 10px 12px; text-align: left; font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }
    .findings-table td { padding: 10px 12px; border-bottom: 1px solid var(--border); }
    .findings-table tr:last-child td { border-bottom: none; }
    .level-badge { padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
    .level-CRITICAL { background: rgba(248,113,113,0.2); color: var(--danger); }
    .level-HIGH { background: rgba(251,191,36,0.2); color: var(--warning); }
    .level-MEDIUM { background: rgba(96,165,250,0.2); color: var(--info); }
    .level-LOW { background: rgba(74,222,128,0.2); color: var(--success); }

    /* Recommendations */
    .rec-card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 10px; }
    .rec-header { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
    .rec-savings { background: rgba(74,222,128,0.15); color: var(--success); font-size: 13px; font-weight: 700; padding: 3px 10px; border-radius: 20px; margin-left: auto; white-space: nowrap; }
    .rec-title { font-size: 15px; font-weight: 600; }
    .rec-desc { font-size: 13px; color: var(--text-muted); }
    .prio-P0 { color: var(--danger); font-size: 11px; font-weight: 700; }
    .prio-P1 { color: var(--warning); font-size: 11px; font-weight: 700; }
    .prio-P2 { color: var(--info); font-size: 11px; font-weight: 700; }
    .prio-P3 { color: var(--text-muted); font-size: 11px; font-weight: 700; }

    /* Empty state */
    .empty-state { text-align: center; color: var(--text-muted); padding: 32px; font-size: 14px; }

    /* Export button */
    .export-row { display: flex; justify-content: flex-end; margin-bottom: 16px; }

    /* Error */
    .error-box { background: rgba(248,113,113,0.1); border: 1px solid var(--danger); border-radius: 8px; padding: 16px; color: var(--danger); margin-bottom: 20px; display: none; }

    /* Account spend table */
    .account-table-wrap { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; margin-bottom: 32px; display: none; }
    .account-table-wrap.visible { display: block; }
    .account-table { width: 100%; border-collapse: collapse; font-size: 14px; }
    .account-table th { background: var(--surface2); color: var(--text-muted); font-weight: 600; padding: 10px 16px; text-align: left; font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }
    .account-table td { padding: 10px 16px; border-bottom: 1px solid var(--border); }
    .account-table tr:last-child td { border-bottom: none; }
    .account-bar-cell { width: 35%; }
    .account-bar-bg { background: var(--surface2); border-radius: 4px; height: 8px; overflow: hidden; }
    .account-bar-fill { background: var(--primary); height: 8px; border-radius: 4px; transition: width 0.4s ease; }
    .account-id { font-family: monospace; font-size: 12px; color: var(--text-muted); }
    .account-table tr.expandable { cursor: pointer; transition: background 0.15s; }
    .account-table tr.expandable:hover { background: var(--surface2); }
    .account-table tr.expandable td:first-child::before { content: '\\25B6 '; font-size: 10px; color: var(--text-muted); display: inline-block; }
    .account-table tr.expandable.expanded td:first-child::before { content: '\\25BC '; color: var(--primary); }
    .account-service-row { display: none; background: rgba(108,143,255,0.04); }
    .account-service-row.visible { display: table-row; }
    .service-breakdown-cell { padding: 0 16px 12px 32px !important; border-bottom: 1px solid var(--border); }
    .service-list { display: flex; flex-direction: column; gap: 4px; margin-top: 8px; }
    .service-row { display: flex; align-items: center; gap: 10px; font-size: 12px; }
    .service-name { flex: 1; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 280px; }
    .service-cost { color: var(--text); font-weight: 600; white-space: nowrap; min-width: 80px; text-align: right; }
    .service-bar-bg { flex: 2; background: var(--surface2); border-radius: 3px; height: 6px; overflow: hidden; }
    .service-bar-fill { height: 6px; border-radius: 3px; background: var(--primary); }

    /* AWS credentials panel */
    .aws-panel { background: var(--surface2); border: 1px solid var(--border); border-radius: 10px; padding: 16px 20px; margin-top: 12px; display: none; }
    .aws-panel.visible { display: block; }
    .aws-panel-title { font-size: 13px; font-weight: 600; color: var(--warning); margin-bottom: 12px; display: flex; align-items: center; gap: 6px; }
    .aws-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    @media (max-width: 600px) { .aws-fields { grid-template-columns: 1fr; } }
    .aws-field { display: flex; flex-direction: column; gap: 4px; }
    .aws-field label { font-size: 11px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; }
    .aws-field input { background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; font-size: 13px; font-family: monospace; outline: none; }
    .aws-field input:focus { border-color: var(--primary); }
    .aws-field input::placeholder { color: var(--text-muted); opacity: 0.6; }
    .aws-status { font-size: 12px; margin-top: 8px; padding: 6px 10px; border-radius: 6px; display: none; }
    .aws-status.ok { background: rgba(74,222,128,0.1); color: var(--success); display: block; }
    .aws-status.err { background: rgba(248,113,113,0.1); color: var(--danger); display: block; }
  </style>
</head>
<body>

<header>
  <div class="logo">Terra<span>FinOps</span> Intelligence</div>
  <div class="badge">v{version}</div>
  <button class="lang-btn" id="langBtn" onclick="toggleLang()">PT</button>
</header>

<main>
  <!-- Upload Section -->
  <div class="upload-card" id="uploadCard">
    <h2 data-i18n="upload_title">Analyze Your Terraform Infrastructure</h2>
    <p data-i18n="upload_sub">Paste HCL code or upload your Terraform files — instant cost analysis, risk detection, and optimization recommendations.</p>

    <!-- Mode Tabs -->
    <div class="tabs">
      <button class="tab-btn active" onclick="switchTab('paste')" data-i18n="tab_paste">Paste HCL</button>
      <button class="tab-btn" onclick="switchTab('files')"><span data-i18n="tab_files">Upload Files</span> <span id="fileCountBadge" class="file-count-badge" style="display:none;">0</span></button>
      <button class="tab-btn" onclick="switchTab('folder')" data-i18n="tab_folder">Upload Folder</button>
    </div>

    <!-- Tab: Paste HCL -->
    <div id="tabPaste" class="tab-pane active">
      <textarea id="hclInput" data-i18n-placeholder="hcl_placeholder" placeholder="# Paste your Terraform HCL here..."></textarea>
    </div>

    <!-- Tab: Upload Files -->
    <div id="tabFiles" class="tab-pane">
      <input type="file" id="fileInput" multiple accept=".tf,.tfvars" onchange="handleFiles(this.files)">
      <div class="drop-zone" id="dropZoneFiles" onclick="document.getElementById('fileInput').click()"
           ondragover="dragOver(event,'dropZoneFiles')" ondragleave="dragLeave('dropZoneFiles')" ondrop="dropFiles(event,'dropZoneFiles')">
        <div class="drop-zone-icon">📁</div>
        <div class="drop-zone-title" data-i18n="files_zone_title">Select .tf files</div>
        <div class="drop-zone-sub" data-i18n="files_zone_sub">Click to browse or drag &amp; drop your .tf files here</div>
        <button class="btn" onclick="event.stopPropagation();document.getElementById('fileInput').click()" data-i18n="browse_files">Browse Files</button>
        <div class="drop-zone-hint" data-i18n="files_zone_hint">Supports multiple .tf files — contents will be merged for analysis</div>
      </div>
      <div id="fileListFiles"></div>
    </div>

    <!-- Tab: Upload Folder -->
    <div id="tabFolder" class="tab-pane">
      <input type="file" id="folderInput" webkitdirectory multiple onchange="handleFiles(this.files)">
      <div class="drop-zone" id="dropZoneFolder" onclick="document.getElementById('folderInput').click()"
           ondragover="dragOver(event,'dropZoneFolder')" ondragleave="dragLeave('dropZoneFolder')" ondrop="dropFiles(event,'dropZoneFolder')">
        <div class="drop-zone-icon">🗂️</div>
        <div class="drop-zone-title" data-i18n="folder_zone_title">Select a Terraform directory</div>
        <div class="drop-zone-sub" data-i18n="folder_zone_sub">Click to choose a folder — all .tf files inside will be loaded recursively</div>
        <button class="btn" onclick="event.stopPropagation();document.getElementById('folderInput').click()" data-i18n="browse_folder">Browse Folder</button>
        <div class="drop-zone-hint" data-i18n="folder_zone_hint">All .tf files in the folder and subfolders will be merged for analysis</div>
      </div>
      <div id="fileListFolder"></div>
    </div>

    <div class="options-row">
      <label class="option-toggle"><input type="checkbox" id="optCarbon"> <span data-i18n="opt_carbon">Include Carbon Footprint</span></label>
      <label class="option-toggle"><input type="checkbox" id="optActuals" onchange="toggleAwsPanel()"> <span data-i18n="opt_actuals">Compare AWS Actuals</span></label>
    </div>

    <!-- AWS Credentials Panel -->
    <div class="aws-panel" id="awsPanel">
      <div class="aws-panel-title" data-i18n="aws_panel_title">&#9888; AWS Credentials — used only for this request, never stored on the server</div>
      <div class="aws-fields">
        <div class="aws-field">
          <label data-i18n="aws_key_id">Access Key ID</label>
          <input type="text" id="awsKeyId" placeholder="AKIAIOSFODNN7EXAMPLE" autocomplete="off" spellcheck="false">
        </div>
        <div class="aws-field">
          <label data-i18n="aws_secret">Secret Access Key</label>
          <input type="password" id="awsSecretKey" placeholder="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY" autocomplete="off">
        </div>
        <div class="aws-field">
          <label data-i18n="aws_region">Region</label>
          <input type="text" id="awsRegion" placeholder="us-east-1" value="us-east-1">
        </div>
        <div class="aws-field">
          <label data-i18n="aws_token">Session Token (optional)</label>
          <input type="password" id="awsSessionToken" data-i18n-placeholder="aws_token_placeholder" placeholder="For temporary credentials (STS/SSO)" autocomplete="off">
        </div>
      </div>
      <div id="awsStatus" class="aws-status"></div>
    </div>

    <div class="row-btns">
      <button class="btn" id="analyzeBtn" onclick="analyze()" data-i18n="btn_analyze">Analyze Infrastructure</button>
      <button class="btn btn-outline" onclick="loadExample()" data-i18n="btn_example">Load Example</button>
      <button class="btn btn-outline" id="clearFilesBtn" onclick="clearFiles()" style="display:none;" data-i18n="btn_clear">Clear Files</button>
    </div>
    <div class="spinner" id="spinner" style="margin-top:16px;"></div>
  </div>

  <div class="error-box" id="errorBox"></div>

  <!-- Results Section -->
  <div id="results">
    <div class="export-row">
      <button class="btn btn-outline" onclick="exportJSON()" data-i18n="btn_export">Export JSON</button>
    </div>

    <!-- KPI Cards Row 1 -->
    <div class="section-title" data-i18n="section_summary">Summary</div>
    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label" data-i18n="kpi_monthly_cost">Monthly Cost</div>
        <div class="kpi-value blue" id="kpiCost">—</div>
        <div class="kpi-sub" id="kpiAnnual">—</div>
      </div>
      <div class="kpi">
        <div class="kpi-label" data-i18n="kpi_risk">Risk Score</div>
        <div class="kpi-value" id="kpiRisk">—</div>
        <div class="kpi-sub" id="kpiFindings">—</div>
      </div>
      <div class="kpi">
        <div class="kpi-label" data-i18n="kpi_savings">Monthly Savings</div>
        <div class="kpi-value green" id="kpiSavings">—</div>
        <div class="kpi-sub" id="kpiRecs">—</div>
      </div>
      <div class="kpi">
        <div class="kpi-label" data-i18n="kpi_resources">Resources</div>
        <div class="kpi-value" id="kpiResources">—</div>
        <div class="kpi-sub" id="kpiPolicy">—</div>
      </div>
    </div>

    <!-- KPI Cards Row 2 (carbon + accuracy — shown conditionally) -->
    <div class="kpi-grid kpi-extra" id="kpiExtraRow" style="margin-top:0;margin-bottom:32px;">
      <div class="kpi" id="carbonKpi" style="display:none;">
        <div class="kpi-label" data-i18n="kpi_carbon">Carbon Footprint</div>
        <div class="kpi-value green" id="kpiCarbon">—</div>
        <div class="kpi-sub" id="kpiCarbonSub">—</div>
      </div>
      <div class="kpi" id="accuracyKpi" style="display:none;">
        <div class="kpi-label" data-i18n="kpi_accuracy">Estimate Accuracy</div>
        <div class="kpi-value" id="kpiAccuracy">—</div>
        <div class="kpi-sub" id="kpiActualSpend">—</div>
      </div>
    </div>

    <!-- Per-account spend -->
    <div class="account-table-wrap" id="accountTableWrap">
      <div class="section-title" style="padding:16px 16px 0;margin:0 0 12px;">
        <span data-i18n="section_accounts">Actual Spend by AWS Account — previous month</span>
        <span style="font-size:12px;font-weight:400;color:var(--text-muted);margin-left:8px;" data-i18n="section_accounts_hint">(click an account to see service composition)</span>
      </div>
      <table class="account-table">
        <thead><tr>
          <th data-i18n="th_account">Account</th>
          <th data-i18n="th_account_id">Account ID</th>
          <th data-i18n="th_actual_spend">Actual Spend</th>
          <th style="width:35%" data-i18n="th_distribution">Distribution</th>
        </tr></thead>
        <tbody id="accountTableBody"></tbody>
      </table>
    </div>

    <!-- Charts -->
    <div class="section-title" data-i18n="section_cost_breakdown">Cost Breakdown</div>
    <div class="charts-grid">
      <div class="chart-card">
        <h3 data-i18n="chart_cost_category">Cost by Category</h3>
        <canvas id="donutChart"></canvas>
      </div>
      <div class="chart-card">
        <h3 data-i18n="chart_arch_score">Architecture Score</h3>
        <canvas id="radarChart"></canvas>
      </div>
    </div>

    <!-- Risk Findings -->
    <div style="display:flex;align-items:center;gap:16px;margin-bottom:12px;">
      <div class="section-title" id="findingsTitle" style="margin-bottom:0;" data-i18n="section_findings">Risk Findings</div>
      <label style="display:flex;align-items:center;gap:6px;cursor:pointer;font-size:13px;color:var(--text-muted);user-select:none;">
        <input type="checkbox" id="costOnlyFilter" onchange="applyFindingsFilter()" style="accent-color:var(--primary);width:15px;height:15px;cursor:pointer;">
        <span data-i18n="filter_cost_only">Show cost findings only</span>
      </label>
    </div>
    <div id="findingsContainer" style="background:var(--surface);border:1px solid var(--border);border-radius:12px;overflow:hidden;margin-bottom:32px;">
      <table class="findings-table">
        <thead><tr>
          <th data-i18n="th_severity">Severity</th>
          <th data-i18n="th_rule">Rule</th>
          <th data-i18n="th_resource">Resource</th>
          <th data-i18n="th_description">Description</th>
          <th data-i18n="th_category">Category</th>
          <th data-i18n="th_cost_impact">Cost Impact</th>
        </tr></thead>
        <tbody id="findingsBody"></tbody>
      </table>
    </div>

    <!-- Recommendations -->
    <div style="display:flex;align-items:center;gap:16px;margin-bottom:12px;">
      <div class="section-title" id="recsTitle" style="margin-bottom:0;" data-i18n="section_recs">Recommendations</div>
      <label style="display:flex;align-items:center;gap:6px;cursor:pointer;font-size:13px;color:var(--text-muted);user-select:none;">
        <input type="checkbox" id="recsWithSavingsFilter" onchange="applyRecsFilter()" style="accent-color:var(--primary);width:15px;height:15px;cursor:pointer;">
        <span data-i18n="filter_savings_only">With savings only</span>
      </label>
    </div>
    <div id="recsContainer"></div>
  </div>
</main>

<script>
// ── i18n ─────────────────────────────────────────────────────────────────────
let _lang = localStorage.getItem('tfi_lang') || 'en';

const TRANSLATIONS = {
  en: {
    upload_title: 'Analyze Your Terraform Infrastructure',
    upload_sub: 'Paste HCL code or upload your Terraform files — instant cost analysis, risk detection, and optimization recommendations.',
    tab_paste: 'Paste HCL',
    tab_files: 'Upload Files',
    tab_folder: 'Upload Folder',
    hcl_placeholder: '# Paste your Terraform HCL here...\\nresource \\"aws_instance\\" \\"web\\" {\\n  instance_type = \\"t3.large\\"\\n}',
    files_zone_title: 'Select .tf files',
    files_zone_sub: 'Click to browse or drag & drop your .tf files here',
    files_zone_hint: 'Supports multiple .tf files — contents will be merged for analysis',
    folder_zone_title: 'Select a Terraform directory',
    folder_zone_sub: 'Click to choose a folder — all .tf files inside will be loaded recursively',
    folder_zone_hint: 'All .tf files in the folder and subfolders will be merged for analysis',
    browse_files: 'Browse Files',
    browse_folder: 'Browse Folder',
    opt_carbon: 'Include Carbon Footprint',
    opt_actuals: 'Compare AWS Actuals',
    aws_panel_title: '⚠ AWS Credentials — used only for this request, never stored on the server',
    aws_key_id: 'Access Key ID',
    aws_secret: 'Secret Access Key',
    aws_region: 'Region',
    aws_token: 'Session Token (optional)',
    aws_token_placeholder: 'For temporary credentials (STS/SSO)',
    btn_analyze: 'Analyze Infrastructure',
    btn_example: 'Load Example',
    btn_clear: 'Clear Files',
    btn_export: 'Export JSON',
    section_summary: 'Summary',
    section_cost_breakdown: 'Cost Breakdown',
    section_findings: 'Risk Findings',
    section_recs: 'Recommendations',
    section_accounts: 'Actual Spend by AWS Account — previous month',
    section_accounts_hint: '(click an account to see service composition)',
    kpi_monthly_cost: 'Monthly Cost',
    kpi_risk: 'Risk Score',
    kpi_savings: 'Monthly Savings',
    kpi_resources: 'Resources',
    kpi_carbon: 'Carbon Footprint',
    kpi_accuracy: 'Estimate Accuracy',
    chart_cost_category: 'Cost by Category',
    chart_arch_score: 'Architecture Score',
    th_severity: 'Severity',
    th_rule: 'Rule',
    th_resource: 'Resource',
    th_description: 'Description',
    th_category: 'Category',
    th_cost_impact: 'Cost Impact',
    th_account: 'Account',
    th_account_id: 'Account ID',
    th_actual_spend: 'Actual Spend',
    th_distribution: 'Distribution',
    filter_cost_only: 'Show cost findings only',
    filter_savings_only: 'With savings only',
    year_suffix: '/year',
    findings_summary: (n, c) => `${n} findings (${c} critical)`,
    recs_summary: n => `${n} recommendations`,
    policy_pass: '✅ Policy passed',
    policy_fail: '❌ Policy violations',
    actual_last_month: v => `Actual last month: $${v}`,
    save_per_mo: v => `Save $${v}/mo`,
    aws_enter_creds: 'Please enter Access Key ID and Secret Access Key to use this feature.',
    aws_connected: 'Connected — fetched last month spend from AWS Cost Explorer.',
    aws_no_data: 'Credentials accepted but no Cost Explorer data returned. Check permissions (ce:GetCostAndUsage).',
    err_no_hcl: 'Please enter Terraform HCL code or switch to the Upload tab.',
    err_no_files: 'No files loaded. Please select .tf files or a Terraform folder first.',
    err_no_tf_files: 'No .tf files found in selection. Please select Terraform files or a Terraform directory.',
    err_no_resources: 'No AWS resources found in the uploaded files. If your Terraform uses module calls (module \\"xxx\\" {}), the resources are defined in the module source directories. Make sure to include those directories in your upload, or select the modules/ folder directly.',
    err_network: e => `Network error: ${e}`,
    err_analysis_failed: 'Analysis failed',
    empty_findings: 'No detailed findings — run analysis first.',
    empty_cost_findings: 'No cost findings detected.',
    empty_recs: 'No detailed recommendations — run analysis first.',
    empty_cost_recs: 'No recommendations with direct cost savings detected.',
    cat_overprovisioning: 'Rightsizing',
    cat_missing_lifecycle: 'Lifecycle',
    cat_autoscaling: 'Autoscaling',
    cat_pricing_model: 'Pricing',
    cat_networking: 'Networking',
    cat_storage: 'Storage',
    cat_missing_tags: 'Governance',
    cat_security: 'Security',
    cat_environment: 'Environment',
    cat_observability: 'Observability',
    cat_tagging: 'Governance',
    cat_rightsizing: 'Rightsizing',
    cat_architecture: 'Architecture',
    cat_general: 'General',
    radar_tagging: 'Tagging',
    radar_rightsizing: 'Rightsizing',
    radar_elasticity: 'Elasticity',
    radar_multiaz: 'Multi-AZ',
    lang_switch_to: 'PT',
  },
  pt: {
    upload_title: 'Analise sua Infraestrutura Terraform',
    upload_sub: 'Cole o código HCL ou faça upload dos seus arquivos Terraform — análise de custo, detecção de risco e recomendações de otimização instantâneas.',
    tab_paste: 'Colar HCL',
    tab_files: 'Upload de Arquivos',
    tab_folder: 'Upload de Pasta',
    hcl_placeholder: '# Cole seu HCL Terraform aqui...\\nresource \\"aws_instance\\" \\"web\\" {\\n  instance_type = \\"t3.large\\"\\n}',
    files_zone_title: 'Selecionar arquivos .tf',
    files_zone_sub: 'Clique para navegar ou arraste seus arquivos .tf aqui',
    files_zone_hint: 'Suporta múltiplos arquivos .tf — os conteúdos serão mesclados para análise',
    folder_zone_title: 'Selecionar um diretório Terraform',
    folder_zone_sub: 'Clique para escolher uma pasta — todos os arquivos .tf serão carregados recursivamente',
    folder_zone_hint: 'Todos os arquivos .tf da pasta e subpastas serão mesclados para análise',
    browse_files: 'Escolher Arquivos',
    browse_folder: 'Escolher Pasta',
    opt_carbon: 'Incluir Pegada de Carbono',
    opt_actuals: 'Comparar com AWS Real',
    aws_panel_title: '⚠ Credenciais AWS — usadas apenas nesta requisição, nunca armazenadas no servidor',
    aws_key_id: 'Access Key ID',
    aws_secret: 'Secret Access Key',
    aws_region: 'Região',
    aws_token: 'Session Token (opcional)',
    aws_token_placeholder: 'Para credenciais temporárias (STS/SSO)',
    btn_analyze: 'Analisar Infraestrutura',
    btn_example: 'Carregar Exemplo',
    btn_clear: 'Limpar Arquivos',
    btn_export: 'Exportar JSON',
    section_summary: 'Resumo',
    section_cost_breakdown: 'Distribuição de Custos',
    section_findings: 'Achados de Risco',
    section_recs: 'Recomendações',
    section_accounts: 'Gasto Real por Conta AWS — mês anterior',
    section_accounts_hint: '(clique em uma conta para ver a composição de serviços)',
    kpi_monthly_cost: 'Custo Mensal',
    kpi_risk: 'Score de Risco',
    kpi_savings: 'Economia Mensal',
    kpi_resources: 'Recursos',
    kpi_carbon: 'Pegada de Carbono',
    kpi_accuracy: 'Precisão da Estimativa',
    chart_cost_category: 'Custo por Categoria',
    chart_arch_score: 'Score de Arquitetura',
    th_severity: 'Severidade',
    th_rule: 'Regra',
    th_resource: 'Recurso',
    th_description: 'Descrição',
    th_category: 'Categoria',
    th_cost_impact: 'Impacto de Custo',
    th_account: 'Conta',
    th_account_id: 'Account ID',
    th_actual_spend: 'Gasto Real',
    th_distribution: 'Distribuição',
    filter_cost_only: 'Mostrar apenas achados de custo',
    filter_savings_only: 'Apenas com economia',
    year_suffix: '/ano',
    findings_summary: (n, c) => `${n} achados (${c} críticos)`,
    recs_summary: n => `${n} recomendações`,
    policy_pass: '✅ Políticas aprovadas',
    policy_fail: '❌ Violações de política',
    actual_last_month: v => `Real mês anterior: $${v}`,
    save_per_mo: v => `Economiza $${v}/mês`,
    aws_enter_creds: 'Por favor, insira o Access Key ID e Secret Access Key para usar este recurso.',
    aws_connected: 'Conectado — dados do AWS Cost Explorer carregados com sucesso.',
    aws_no_data: 'Credenciais aceitas, mas nenhum dado retornado. Verifique as permissões (ce:GetCostAndUsage).',
    err_no_hcl: 'Por favor, insira código HCL Terraform ou mude para a aba de Upload.',
    err_no_files: 'Nenhum arquivo carregado. Selecione arquivos .tf ou uma pasta Terraform primeiro.',
    err_no_tf_files: 'Nenhum arquivo .tf encontrado na seleção. Selecione arquivos Terraform ou um diretório Terraform.',
    err_no_resources: 'Nenhum recurso AWS encontrado nos arquivos enviados. Se o Terraform usa módulos (module \\"xxx\\" {}), os recursos estão nos diretórios dos módulos. Inclua esses diretórios no upload, ou selecione a pasta modules/ diretamente.',
    err_network: e => `Erro de rede: ${e}`,
    err_analysis_failed: 'Análise falhou',
    empty_findings: 'Nenhum achado detalhado — execute a análise primeiro.',
    empty_cost_findings: 'Nenhum achado de custo detectado.',
    empty_recs: 'Nenhuma recomendação detalhada — execute a análise primeiro.',
    empty_cost_recs: 'Nenhuma recomendação com economia direta de custo.',
    cat_overprovisioning: 'Dimensionamento',
    cat_missing_lifecycle: 'Ciclo de Vida',
    cat_autoscaling: 'Auto Scaling',
    cat_pricing_model: 'Modelo de Preço',
    cat_networking: 'Rede',
    cat_storage: 'Armazenamento',
    cat_missing_tags: 'Governança',
    cat_security: 'Segurança',
    cat_environment: 'Ambiente',
    cat_observability: 'Observabilidade',
    cat_tagging: 'Governança',
    cat_rightsizing: 'Dimensionamento',
    cat_architecture: 'Arquitetura',
    cat_general: 'Geral',
    radar_tagging: 'Tagueamento',
    radar_rightsizing: 'Dimensionamento',
    radar_elasticity: 'Elasticidade',
    radar_multiaz: 'Multi-AZ',
    lang_switch_to: 'EN',
  }
};

function t(key, ...args) {
  const val = TRANSLATIONS[_lang][key] ?? TRANSLATIONS['en'][key] ?? key;
  return typeof val === 'function' ? val(...args) : val;
}

function applyTranslations() {
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.dataset.i18n;
    const val = TRANSLATIONS[_lang][key];
    if (typeof val === 'string') el.textContent = val;
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const key = el.dataset.i18nPlaceholder;
    const val = TRANSLATIONS[_lang][key];
    if (typeof val === 'string') el.placeholder = val;
  });
  document.getElementById('langBtn').textContent = t('lang_switch_to');
  document.documentElement.lang = _lang;
  // Re-render results if available (updates dynamic text + chart labels)
  if (_lastResult) renderResults(_lastResult);
}

function toggleLang() {
  _lang = _lang === 'en' ? 'pt' : 'en';
  localStorage.setItem('tfi_lang', _lang);
  applyTranslations();
}

// ── State ─────────────────────────────────────────────────────────────────────
let _lastResult = null;
let donutChart = null;
let radarChart = null;
let _activeTab = 'paste';
let _loadedFiles = [];

// ── AWS credentials panel ─────────────────────────────────────────────────────
function toggleAwsPanel() {
  const checked = document.getElementById('optActuals').checked;
  document.getElementById('awsPanel').classList.toggle('visible', checked);
}

function _getAwsCredentials() {
  const keyId = document.getElementById('awsKeyId').value.trim();
  const secret = document.getElementById('awsSecretKey').value.trim();
  if (!keyId || !secret) return null;
  const creds = { aws_access_key_id: keyId, aws_secret_access_key: secret };
  const region = document.getElementById('awsRegion').value.trim();
  if (region) creds.region = region;
  const token = document.getElementById('awsSessionToken').value.trim();
  if (token) creds.aws_session_token = token;
  return creds;
}

function _showAwsStatus(msg, isOk) {
  const el = document.getElementById('awsStatus');
  el.textContent = msg;
  el.className = 'aws-status ' + (isOk ? 'ok' : 'err');
}

const EXAMPLE_HCL = `resource "aws_instance" "web" {
  instance_type = "m5.4xlarge"
  ami           = "ami-0c55b159cbfafe1f0"
  tags = {
    Environment = "prod"
  }
}

resource "aws_db_instance" "main" {
  identifier        = "prod-db"
  instance_class    = "db.r5.2xlarge"
  engine            = "postgres"
  engine_version    = "15"
  username          = "admin"
  password          = "changeme123"
  publicly_accessible = true
  skip_final_snapshot = true
}

resource "aws_nat_gateway" "az1" {
  subnet_id     = "subnet-aaa"
  allocation_id = "eip-aaa"
}

resource "aws_nat_gateway" "az2" {
  subnet_id     = "subnet-bbb"
  allocation_id = "eip-bbb"
}

resource "aws_lambda_function" "processor" {
  function_name = "data-processor"
  runtime       = "python3.12"
  handler       = "main.handler"
  memory_size   = 3008
  timeout       = 900
  filename      = "lambda.zip"
  role          = "arn:aws:iam::123:role/lambda"
}`;

// ── Tab management ────────────────────────────────────────────────────────────
function switchTab(name) {
  _activeTab = name;
  document.querySelectorAll('.tab-btn').forEach((b, i) => {
    b.classList.toggle('active', ['paste','files','folder'][i] === name);
  });
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.getElementById('tab' + name.charAt(0).toUpperCase() + name.slice(1)).classList.add('active');
}

// ── File handling ─────────────────────────────────────────────────────────────
function formatSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function handleFiles(fileList) {
  const tfFiles = Array.from(fileList).filter(f => f.name.endsWith('.tf') || f.name.endsWith('.tfvars'));
  if (tfFiles.length === 0) {
    showError(t('err_no_tf_files'));
    return;
  }
  _loadedFiles = [];
  let loaded = 0;
  const listId = _activeTab === 'files' ? 'fileListFiles' : 'fileListFolder';
  document.getElementById(listId).innerHTML = '<div class="file-list" id="fileItems_' + listId + '"></div>';
  tfFiles.forEach(file => {
    const reader = new FileReader();
    reader.onload = e => {
      _loadedFiles.push({ name: file.name, path: file.webkitRelativePath || file.name, content: e.target.result });
      loaded++;
      const item = document.createElement('div');
      item.className = 'file-item';
      item.innerHTML = '<span style="color:var(--success);">\\u2713</span><span class="file-item-name" title="' + (file.webkitRelativePath || file.name) + '">' + (file.webkitRelativePath || file.name) + '</span><span class="file-item-size">' + formatSize(file.size) + '</span>';
      document.getElementById('fileItems_' + listId).appendChild(item);
      if (loaded === tfFiles.length) {
        _loadedFiles.sort((a, b) => a.path.localeCompare(b.path));
        const badge = document.getElementById('fileCountBadge');
        badge.textContent = _loadedFiles.length;
        badge.style.display = 'inline-block';
        document.getElementById('clearFilesBtn').style.display = 'inline-block';
      }
    };
    reader.readAsText(file);
  });
}

function clearFiles() {
  _loadedFiles = [];
  document.getElementById('fileListFiles').innerHTML = '';
  document.getElementById('fileListFolder').innerHTML = '';
  document.getElementById('fileInput').value = '';
  document.getElementById('folderInput').value = '';
  document.getElementById('fileCountBadge').style.display = 'none';
  document.getElementById('clearFilesBtn').style.display = 'none';
}

// ── Drag & drop ───────────────────────────────────────────────────────────────
function dragOver(event, zoneId) {
  event.preventDefault();
  document.getElementById(zoneId).classList.add('dragover');
}
function dragLeave(zoneId) {
  document.getElementById(zoneId).classList.remove('dragover');
}
function dropFiles(event, zoneId) {
  event.preventDefault();
  document.getElementById(zoneId).classList.remove('dragover');
  const items = event.dataTransfer.items;
  if (items) {
    const filePromises = [];
    for (let i = 0; i < items.length; i++) {
      const item = items[i];
      if (item.kind === 'file') {
        const entry = item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
        if (entry) {
          filePromises.push(traverseEntry(entry));
        } else {
          const f = item.getAsFile();
          if (f) filePromises.push(Promise.resolve([f]));
        }
      }
    }
    Promise.all(filePromises).then(results => {
      const allFiles = results.flat();
      if (allFiles.length > 0) {
        const dt = new DataTransfer();
        allFiles.forEach(f => dt.items.add(f));
        handleFiles(dt.files);
      }
    });
  } else {
    handleFiles(event.dataTransfer.files);
  }
}

function traverseEntry(entry) {
  if (entry.isFile) {
    return new Promise(resolve => { entry.file(f => resolve([f])); });
  } else if (entry.isDirectory) {
    const reader = entry.createReader();
    return new Promise(resolve => {
      const allEntries = [];
      function readBatch() {
        reader.readEntries(entries => {
          if (entries.length === 0) {
            Promise.all(allEntries.map(traverseEntry)).then(r => resolve(r.flat()));
          } else {
            allEntries.push(...entries);
            readBatch();
          }
        });
      }
      readBatch();
    });
  }
  return Promise.resolve([]);
}

// ── Main analyze ──────────────────────────────────────────────────────────────
function loadExample() {
  switchTab('paste');
  document.getElementById('hclInput').value = EXAMPLE_HCL;
}

async function analyze() {
  const includeCarbon = document.getElementById('optCarbon').checked;
  const compareActuals = document.getElementById('optActuals').checked;
  const awsCreds = compareActuals ? _getAwsCredentials() : null;
  if (compareActuals && !awsCreds) {
    _showAwsStatus(t('aws_enter_creds'), false);
    document.getElementById('awsPanel').classList.add('visible');
    return;
  }
  if (awsCreds) document.getElementById('awsStatus').className = 'aws-status';

  document.getElementById('spinner').style.display = 'block';
  document.getElementById('results').style.display = 'none';
  document.getElementById('errorBox').style.display = 'none';
  document.getElementById('analyzeBtn').disabled = true;

  try {
    let resp, data;
    if (_activeTab === 'paste') {
      const hcl = document.getElementById('hclInput').value.trim();
      if (!hcl) { showError(t('err_no_hcl')); return; }
      const body = { terraform_hcl: hcl, include_carbon: includeCarbon, compare_actuals: compareActuals };
      if (awsCreds) body.aws_credentials = awsCreds;
      resp = await fetch('/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    } else {
      if (_loadedFiles.length === 0) { showError(t('err_no_files')); return; }
      const body = {
        files: _loadedFiles.map(f => f.content),
        filenames: _loadedFiles.map(f => f.path),
        include_carbon: includeCarbon,
        compare_actuals: compareActuals,
      };
      if (awsCreds) body.aws_credentials = awsCreds;
      resp = await fetch('/analyze/files', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    }

    data = await resp.json();
    if (!resp.ok) { showError(data.detail || t('err_analysis_failed')); return; }

    if (compareActuals && awsCreds) {
      if (data.actual_spend_usd !== null && data.actual_spend_usd !== undefined) {
        _showAwsStatus(t('aws_connected'), true);
      } else {
        _showAwsStatus(t('aws_no_data'), false);
      }
    }

    if (data.resource_count === 0) {
      showError(t('err_no_resources'));
      return;
    }
    _lastResult = data;
    renderResults(data);
  } catch (e) {
    showError(t('err_network', e.message));
  } finally {
    document.getElementById('spinner').style.display = 'none';
    document.getElementById('analyzeBtn').disabled = false;
  }
}

function renderResults(d) {
  document.getElementById('kpiCost').textContent = '$' + d.total_monthly_cost_usd.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  document.getElementById('kpiAnnual').textContent = '$' + d.total_annual_cost_usd.toLocaleString('en-US', {minimumFractionDigits: 2}) + t('year_suffix');

  const riskEl = document.getElementById('kpiRisk');
  riskEl.textContent = d.risk_score + '/100';
  riskEl.className = 'kpi-value ' + (d.risk_score >= 70 ? 'red' : d.risk_score >= 40 ? 'yellow' : 'green');
  document.getElementById('kpiFindings').textContent = t('findings_summary', d.risk_findings_count, d.critical_findings);

  document.getElementById('kpiSavings').textContent = '$' + d.estimated_monthly_savings_usd.toLocaleString('en-US', {minimumFractionDigits: 2});
  document.getElementById('kpiRecs').textContent = t('recs_summary', d.recommendations_count);

  document.getElementById('kpiResources').textContent = d.resource_count;
  const policyEl = document.getElementById('kpiPolicy');
  policyEl.className = d.policy_passed ? 'policy-pass' : 'policy-fail';
  policyEl.textContent = d.policy_passed ? t('policy_pass') : t('policy_fail');

  let extraVisible = false;
  if (d.carbon_kg_co2_per_month !== null && d.carbon_kg_co2_per_month !== undefined) {
    document.getElementById('kpiCarbon').textContent = d.carbon_kg_co2_per_month.toFixed(2) + ' kg CO\\u2082/mo';
    document.getElementById('kpiCarbonSub').textContent = (d.carbon_kg_co2_per_month * 12).toFixed(1) + ' kg CO\\u2082' + t('year_suffix');
    document.getElementById('carbonKpi').style.display = 'block';
    extraVisible = true;
  }

  if (d.spend_accuracy_rating) {
    const ratings = { excellent: 'green', good: 'blue', fair: 'yellow', poor: 'red' };
    const accuracyEl = document.getElementById('kpiAccuracy');
    accuracyEl.textContent = d.spend_accuracy_rating.toUpperCase();
    accuracyEl.className = 'kpi-value ' + (ratings[d.spend_accuracy_rating] || '');
    document.getElementById('kpiActualSpend').textContent = t('actual_last_month', (d.actual_spend_usd || 0).toFixed(2));
    document.getElementById('accuracyKpi').style.display = 'block';
    extraVisible = true;
  }

  if (extraVisible) document.getElementById('kpiExtraRow').style.display = 'grid';

  renderAccountTable(d);
  renderDonut(d);
  renderRadar(d);

  document.getElementById('findingsTitle').textContent = t('section_findings') + ' (' + d.risk_findings_count + ')';
  renderFindings(d);
  document.getElementById('recsTitle').textContent = t('section_recs') + ' (' + d.recommendations_count + ')';
  renderRecs(d);

  document.getElementById('results').style.display = 'block';
}

// ── Account table ─────────────────────────────────────────────────────────────
function renderAccountTable(d) {
  const accounts = d.spend_by_account || [];
  const wrap = document.getElementById('accountTableWrap');
  if (accounts.length === 0) { wrap.classList.remove('visible'); return; }

  wrap.classList.add('visible');
  const tbody = document.getElementById('accountTableBody');
  tbody.innerHTML = '';
  const maxCost = accounts[0].cost || 1;

  accounts.forEach((a, idx) => {
    const pct = Math.round((a.cost / maxCost) * 100);
    const isId = a.name === a.id;
    const hasServices = a.services && a.services.length > 0;

    const tr = document.createElement('tr');
    if (hasServices) tr.className = 'expandable';
    tr.innerHTML = `
      <td><strong>${isId ? '—' : a.name}</strong></td>
      <td><span class="account-id">${a.id}</span></td>
      <td style="color:var(--primary);font-weight:600;">$${a.cost.toLocaleString('en-US', {minimumFractionDigits: 2})}</td>
      <td class="account-bar-cell">
        <div class="account-bar-bg"><div class="account-bar-fill" style="width:${pct}%"></div></div>
      </td>`;
    tbody.appendChild(tr);

    if (hasServices) {
      const svcTr = document.createElement('tr');
      svcTr.className = 'account-service-row';
      const topSvcs = a.services.slice(0, 10);
      const maxSvc = topSvcs[0].cost || 1;
      const svcRows = topSvcs.map(s => {
        const sPct = Math.round((s.cost / maxSvc) * 100);
        return `<div class="service-row">
          <span class="service-name" title="${s.name}">${s.name}</span>
          <div class="service-bar-bg"><div class="service-bar-fill" style="width:${sPct}%"></div></div>
          <span class="service-cost">$${s.cost.toLocaleString('en-US', {minimumFractionDigits: 2})}</span>
        </div>`;
      }).join('');
      svcTr.innerHTML = `<td colspan="4" class="service-breakdown-cell"><div class="service-list">${svcRows}</div></td>`;
      tbody.appendChild(svcTr);
      tr.addEventListener('click', () => {
        const expanded = tr.classList.toggle('expanded');
        svcTr.classList.toggle('visible', expanded);
      });
    }
  });
}

// ── Charts ────────────────────────────────────────────────────────────────────
function renderDonut(d) {
  const byCategory = d.cost_by_category || {};
  let categories = Object.keys(byCategory);
  let values = categories.map(k => byCategory[k]);
  if (categories.length === 0 || values.every(v => v === 0)) {
    categories = [t('section_summary')];
    values = [d.total_monthly_cost_usd];
  }
  const palette = ['#6c8fff','#f87171','#4ade80','#fbbf24','#a78bfa','#60a5fa','#fb923c','#e879f9'];
  const colors = categories.map((_, i) => palette[i % palette.length]);
  if (donutChart) donutChart.destroy();
  donutChart = new Chart(document.getElementById('donutChart'), {
    type: 'doughnut',
    data: { labels: categories, datasets: [{ data: values.map(v => +v.toFixed(2)), backgroundColor: colors, borderWidth: 0 }] },
    options: {
      cutout: '65%',
      plugins: {
        legend: { position: 'bottom', labels: { color: '#8891a4', font: { size: 12 }, padding: 12 } },
        tooltip: { callbacks: { label: ctx => ' $' + ctx.raw.toFixed(2) + '/mo' } }
      }
    }
  });
}

function renderRadar(d) {
  const scores = d.architecture_score?.scores || { tagging: 50, rightsizing: 50, elasticity: 50, multi_az: 50 };
  if (radarChart) radarChart.destroy();
  radarChart = new Chart(document.getElementById('radarChart'), {
    type: 'radar',
    data: {
      labels: [t('radar_tagging'), t('radar_rightsizing'), t('radar_elasticity'), t('radar_multiaz')],
      datasets: [{
        data: [scores.tagging ?? 50, scores.rightsizing ?? 50, scores.elasticity ?? 50, scores.multi_az ?? 50],
        backgroundColor: 'rgba(108,143,255,0.15)',
        borderColor: '#6c8fff',
        pointBackgroundColor: '#6c8fff',
        borderWidth: 2
      }]
    },
    options: {
      scales: {
        r: {
          min: 0, max: 100,
          ticks: { color: '#8891a4', stepSize: 25, font: { size: 10 } },
          grid: { color: '#2d3044' },
          pointLabels: { color: '#e8eaf0', font: { size: 12 } }
        }
      },
      plugins: { legend: { display: false } }
    }
  });
}

// ── Findings & Recommendations ────────────────────────────────────────────────
const COST_CATEGORIES = new Set([
  'overprovisioning','missing_lifecycle','autoscaling','pricing_model','networking','storage'
]);

function _isCostFinding(f) {
  return f.estimated_monthly_waste_usd > 0 || COST_CATEGORIES.has(f.category);
}

function _isCostRec(r) {
  return r.estimated_monthly_savings_usd > 0 || COST_CATEGORIES.has(r.category);
}

function _categoryLabel(cat) {
  return t('cat_' + cat) !== ('cat_' + cat) ? t('cat_' + cat) : t('cat_general');
}

function _categoryColor(cat) {
  if (COST_CATEGORIES.has(cat)) return 'var(--warning)';
  if (cat === 'security') return 'var(--danger)';
  if (cat === 'missing_tags' || cat === 'tagging') return 'var(--info)';
  return 'var(--text-muted)';
}

function renderFindings(d) {
  const tbody = document.getElementById('findingsBody');
  tbody.innerHTML = '';
  if (!d.findings || d.findings.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6"><div class="empty-state">' + t('empty_findings') + '</div></td></tr>';
    return;
  }
  const costOnly = document.getElementById('costOnlyFilter').checked;
  const visible = costOnly ? d.findings.filter(_isCostFinding) : d.findings;
  if (visible.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6"><div class="empty-state">' + t('empty_cost_findings') + '</div></td></tr>';
    return;
  }
  visible.forEach(f => {
    const waste = f.estimated_monthly_waste_usd || 0;
    const wasteCell = waste > 0
      ? `<span style="color:var(--warning);font-weight:600;">$${waste.toFixed(2)}/mo</span>`
      : `<span style="color:var(--text-muted);">—</span>`;
    const cat = f.category || '';
    const catHtml = `<span style="font-size:11px;color:${_categoryColor(cat)};background:rgba(255,255,255,0.05);padding:2px 7px;border-radius:10px;">${_categoryLabel(cat)}</span>`;
    tbody.innerHTML += `<tr>
      <td><span class="level-badge level-${f.level}">${f.level}</span></td>
      <td style="font-family:monospace;font-size:12px;">${f.rule_id || '—'}</td>
      <td style="font-size:12px;color:var(--text-muted);">${f.resource_id || '—'}</td>
      <td>${f.description || f.message || '—'}</td>
      <td>${catHtml}</td>
      <td>${wasteCell}</td>
    </tr>`;
  });
}

function applyFindingsFilter() {
  if (_lastResult) renderFindings(_lastResult);
}

function renderRecs(d) {
  const container = document.getElementById('recsContainer');
  container.innerHTML = '';
  if (!d.recommendations || d.recommendations.length === 0) {
    container.innerHTML = '<div class="rec-card"><div class="empty-state">' + t('empty_recs') + '</div></div>';
    return;
  }
  const savingsOnly = document.getElementById('recsWithSavingsFilter').checked;
  const visible = savingsOnly ? d.recommendations.filter(_isCostRec) : d.recommendations;
  if (visible.length === 0) {
    container.innerHTML = '<div class="rec-card"><div class="empty-state">' + t('empty_cost_recs') + '</div></div>';
    return;
  }
  visible.forEach(r => {
    const savings = r.estimated_monthly_savings_usd || 0;
    const savingsHtml = savings > 0
      ? `<span class="rec-savings" style="color:var(--success);">${t('save_per_mo', savings.toFixed(2))}</span>`
      : `<span class="rec-savings" style="color:var(--text-muted);font-size:12px;">${_categoryLabel(r.category)}</span>`;
    container.innerHTML += `<div class="rec-card">
      <div class="rec-header">
        <span class="prio-${r.priority}">${r.priority}</span>
        <span class="rec-title">${r.title}</span>
        ${savingsHtml}
      </div>
      <div class="rec-desc">${r.description || ''}</div>
    </div>`;
  });
}

function applyRecsFilter() {
  if (_lastResult) renderRecs(_lastResult);
}

function showError(msg) {
  const el = document.getElementById('errorBox');
  el.textContent = '\\u26a0\\ufe0f ' + msg;
  el.style.display = 'block';
}

function exportJSON() {
  if (!_lastResult) return;
  const blob = new Blob([JSON.stringify(_lastResult, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'terrafinops-analysis.json';
  a.click();
}

// ── Init ──────────────────────────────────────────────────────────────────────
applyTranslations();

document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') analyze();
});
</script>
</body>
</html>"""


def render_dashboard() -> HTMLResponse:
    """Return the dashboard HTML page."""
    from terrafinops import __version__ as v
    html = _DASHBOARD_HTML.replace("{version}", v)
    return HTMLResponse(content=html)

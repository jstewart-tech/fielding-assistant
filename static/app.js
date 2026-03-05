document.addEventListener('DOMContentLoaded', () => {
    const dashboardGrid = document.getElementById('dashboard-grid');
    const toast = document.getElementById('toast');
    const toastMessage = document.getElementById('toast-message');

    // Modals
    const projectModal = document.getElementById('project-modal');
    const settingsModal = document.getElementById('settings-modal');
    const vendorEmailModal = document.getElementById('vendor-email-modal');
    const clientUpdateModal = document.getElementById('client-update-modal');
    const closeBtns = document.querySelectorAll('.close-modal');

    // State
    let currentProjectsData = [];
    let currentDetailedProject = null;

    // Request Notification Permission on load
    if ("Notification" in window && Notification.permission !== "granted" && Notification.permission !== "denied") {
        Notification.requestPermission();
    }

    function showToast(message) {
        toastMessage.textContent = message;
        toast.classList.add('show');
        setTimeout(() => {
            toast.classList.remove('show');
        }, 3000);
    }

    function sendDesktopNotification(title, body) {
        if ("Notification" in window && Notification.permission === "granted") {
            new Notification(title, { body: body, icon: '/static/favicon.ico' });
        }
    }

    // Modal Handlers
    closeBtns.forEach(btn => btn.addEventListener('click', () => {
        projectModal.classList.add('hidden');
        settingsModal.classList.add('hidden');
        vendorEmailModal.classList.add('hidden');
        clientUpdateModal.classList.add('hidden');
    }));

    document.querySelector('.settings-btn').addEventListener('click', () => {
        settingsModal.classList.remove('hidden');
        loadSettingsProjects();
    });

    // Main Data Fetch
    async function fetchData(isManualSync = false) {
        try {
            if (isManualSync) dashboardGrid.innerHTML = '<div class="loading-state">Syncing live telemetry...</div>';

            const response = await fetch('/api/status');
            const data = await response.json();

            if (data.error) {
                dashboardGrid.innerHTML = `<div class="loading-state" style="color: var(--danger)">Error: ${data.error}</div>`;
                return;
            }

            currentProjectsData = data.projects;
            renderDashboard(currentProjectsData);

            // Check for new stalls/lags to notify
            if (isManualSync) {
                let alertCount = 0;
                currentProjectsData.forEach(p => p.Quotas.forEach(q => {
                    if (q.Status === 'Stalled' || q.Status === 'Lagging') alertCount++;
                }));
                if (alertCount > 0) sendDesktopNotification("Survey Alerts Detected", `Found ${alertCount} quotas requiring attention.`);
            }

        } catch (err) {
            console.error(err);
            dashboardGrid.innerHTML = `<div class="loading-state" style="color: var(--danger)">Failed to connect to Mission Control.</div>`;
        }
    }

    function renderDashboard(projects) {
        if (!projects || projects.length === 0) {
            dashboardGrid.innerHTML = `<div class="loading-state">No active surveys found. Open Settings to add a project.</div>`;
            return;
        }

        dashboardGrid.innerHTML = '';

        projects.forEach(project => {
            const card = document.createElement('div');
            card.className = 'project-card glass-panel clickable-card';
            card.onclick = () => openProjectDetail(project);

            const headerHtml = `
                <div class="project-header">
                    <h3 class="opp-name">${project.Opportunity}</h3>
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <button class="btn-vendor-email btn-secondary" data-survey="${project.Survey_ID}" style="padding: 4px 10px; font-size: 0.7rem;" onclick="event.stopPropagation();">📧 Vendor Email</button>
                        <button class="btn-client-update btn-primary" data-survey="${project.Survey_ID}" style="padding: 4px 10px; font-size: 0.7rem;" onclick="event.stopPropagation();">📈 Client Update</button>
                        <p class="survey-id">${project.Survey_ID}</p>
                    </div>
                </div>
            `;

            // Dashboard cards: show simple quotas (no parent) + sub-quotas, exclude hidden & parent cross-logic quotas
            const simpleQuotas = project.Quotas.filter(q => !q.Is_Sub_Quota && !q.Is_Hidden && !project.Quotas.some(c => c.Parent_Quota === q.Name));
            let subQuotas = project.Quotas.filter(q => q.Is_Sub_Quota && !q.Is_Hidden);

            // Sort sub-quotas by lowest completion percentage
            subQuotas.sort((a, b) => {
                const percA = a.Target > 0 ? (a.Filled / a.Target) : 0;
                const percB = b.Target > 0 ? (b.Filled / b.Target) : 0;
                return percA - percB;
            });
            const worstSubQuotas = subQuotas.slice(0, 3);

            const displayQuotas = [...simpleQuotas, ...worstSubQuotas];

            let quotasHtml = '<div class="quotas-list">';
            displayQuotas.forEach(quota => {
                quotasHtml += generateQuotaHTML(quota);
            });
            if (subQuotas.length > 3) {
                quotasHtml += `<div style="text-align: center; font-size: 0.8rem; color: var(--text-secondary); margin-top: 8px;">+ ${subQuotas.length - 3} more sub-quotas (Click to view)</div>`;
            }
            quotasHtml += '</div>';

            card.innerHTML = headerHtml + quotasHtml;
            dashboardGrid.appendChild(card);
        });

        // Attach vendor email button handlers after cards are rendered
        document.querySelectorAll('.btn-vendor-email').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const surveyId = e.target.dataset.survey;
                const project = currentProjectsData.find(p => p.Survey_ID === surveyId);
                if (project) openVendorEmailModal(project);
            });
        });

        // Attach client update button handlers
        document.querySelectorAll('.btn-client-update').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const surveyId = e.target.dataset.survey;
                const project = currentProjectsData.find(p => p.Survey_ID === surveyId);
                if (project) openClientUpdateModal(project);
            });
        });
    }

    function generateQuotaHTML(quota, showHideBtn = false, surveyId = '') {
        const percent = quota.Target > 0 ? Math.min(100, Math.round((quota.Filled / quota.Target) * 100)) : 0;
        let statusClass = 'status-active';
        let barClass = '';

        if (quota.Status === 'Complete') { statusClass = 'status-complete'; barClass = 'success'; }
        else if (quota.Status === 'Stalled') { statusClass = 'status-stalled'; barClass = 'danger'; }
        else if (quota.Status === 'Lagging') { statusClass = 'status-lagging'; barClass = 'danger'; }

        let trendHtml = '';
        if (quota.Velocity_Score !== undefined && quota.Velocity_Score !== null) {
            let icon = '➖';
            let trendClass = 'trend-flat';
            if (quota.Velocity_Score > 2.0) { icon = '🔥'; trendClass = 'trend-hot'; }
            else if (quota.Velocity_Score > 0) { icon = '📈'; trendClass = 'trend-up'; }

            let estText = quota.Estimated_Completion !== null ? `(Est: ${quota.Estimated_Completion}d)` : '';
            trendHtml = `<span class="quota-trend ${trendClass}" title="${quota.Velocity_Score} completes/hr">${icon} ${quota.Velocity_Score}/hr ${estText}</span>`;
        }

        const hiddenClass = quota.Is_Hidden ? ' quota-hidden' : '';
        const hideBtn = showHideBtn ? `<button class="btn-hide-quota" data-survey="${surveyId}" data-quota="${quota.Name}" data-hidden="${quota.Is_Hidden}" title="${quota.Is_Hidden ? 'Show quota' : 'Hide quota'}" onclick="event.stopPropagation();">${quota.Is_Hidden ? '👁️' : '🚫'}</button>` : '';

        return `
            <div class="quota-item${hiddenClass}">
                <div class="quota-top">
                    <span class="quota-name">${quota.Name}</span>
                    <div style="display: flex; align-items: center; gap: 6px;">
                        ${trendHtml}
                        <span class="quota-status ${statusClass}">${quota.Is_Hidden ? 'Hidden' : quota.Status}</span>
                        ${hideBtn}
                    </div>
                </div>
                <div class="progress-bar-bg">
                    <div class="progress-bar-fill ${barClass}" style="width: ${percent}%"></div>
                </div>
                <div class="quota-stats">
                    <span>${quota.Filled} / ${quota.Target} filled</span>
                    <span>${quota.Remaining} remaining</span>
                </div>
            </div>
        `;
    }

    function openProjectDetail(project) {
        currentDetailedProject = project;
        document.getElementById('modal-project-name').textContent = project.Opportunity + " Details";

        // Group quotas: simple (no parent, no children) vs cross-logic groups
        const parentNames = new Set(project.Quotas.filter(q => q.Parent_Quota).map(q => q.Parent_Quota));
        const simpleQuotas = project.Quotas.filter(q => !q.Is_Sub_Quota && !parentNames.has(q.Name));
        const parentQuotas = project.Quotas.filter(q => parentNames.has(q.Name));

        let html = "";

        // Render simple quotas first
        simpleQuotas.forEach(q => {
            html += generateQuotaHTML(q, true, project.Survey_ID);
        });

        // Render cross-logic groups as collapsible accordions
        parentQuotas.forEach(parent => {
            const children = project.Quotas.filter(q => q.Parent_Quota === parent.Name);
            const percent = parent.Target > 0 ? Math.min(100, Math.round((parent.Filled / parent.Target) * 100)) : 0;

            html += `
                <div class="quota-group">
                    <div class="quota-group-header" onclick="this.parentElement.classList.toggle('expanded')">
                        <span class="quota-group-arrow">▶</span>
                        <span class="quota-name">${parent.Name}</span>
                        <div style="display: flex; align-items: center; gap: 8px; margin-left: auto;">
                            <span class="quota-stats-inline">${parent.Filled} / ${parent.Target} (${percent}%)</span>
                        </div>
                    </div>
                    <div class="quota-group-children">
                        ${children.map(c => generateQuotaHTML(c, true, project.Survey_ID)).join('')}
                    </div>
                </div>
            `;
        });

        document.getElementById('modal-quotas-list').innerHTML = html;
        document.getElementById('btn-toggle-active').onclick = () => toggleProjectState(project.Survey_ID);

        // Attach hide button handlers
        document.querySelectorAll('.btn-hide-quota').forEach(btn => {
            btn.addEventListener('click', async (e) => {
                const surveyId = e.target.dataset.survey;
                const quotaName = e.target.dataset.quota;
                const isHidden = e.target.dataset.hidden === 'true';
                const endpoint = isHidden ? '/api/quotas/unhide' : '/api/quotas/hide';

                await fetch(endpoint, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ survey_id: surveyId, quota_name: quotaName })
                });

                showToast(isHidden ? `"${quotaName}" is now visible.` : `"${quotaName}" hidden.`);
                // Refresh data and re-open the modal
                await fetchData();
                const updatedProject = currentProjectsData.find(p => p.Survey_ID === surveyId);
                if (updatedProject) openProjectDetail(updatedProject);
            });
        });

        projectModal.classList.remove('hidden');
    }

    // --- Settings & Project Management ---
    async function loadSettingsProjects() {
        const tbodyActive = document.getElementById('settings-projects-active');
        const tbodyInactive = document.getElementById('settings-projects-inactive');

        tbodyActive.innerHTML = '<tr><td colspan="5">Loading...</td></tr>';
        tbodyInactive.innerHTML = '<tr><td colspan="4">Loading...</td></tr>';

        try {
            const res = await fetch('/api/projects');
            const data = await res.json();

            // Split and Sort
            let activeProjects = [];
            let inactiveProjects = [];

            data.projects.forEach(p => {
                const isActive = p.Is_Active === true || p.Is_Active === 'TRUE';
                if (isActive) {
                    activeProjects.push(p);
                } else {
                    inactiveProjects.push(p);
                }
            });

            // Sort Active Projects by Target End Date ascending (nulls/empty at end)
            activeProjects.sort((a, b) => {
                if (!a.Target_End_Date && !b.Target_End_Date) return 0;
                if (!a.Target_End_Date) return 1;
                if (!b.Target_End_Date) return -1;
                return new Date(a.Target_End_Date) - new Date(b.Target_End_Date);
            });

            // Sort Inactive Projects descending by Deactivated_At
            inactiveProjects.sort((a, b) => {
                if (!a.Deactivated_At && !b.Deactivated_At) return 0;
                if (!a.Deactivated_At) return 1;
                if (!b.Deactivated_At) return -1;
                return new Date(b.Deactivated_At) - new Date(a.Deactivated_At);
            });

            // Render Active
            tbodyActive.innerHTML = '';
            if (activeProjects.length === 0) {
                tbodyActive.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-secondary);">No active projects</td></tr>';
            } else {
                activeProjects.forEach(p => {
                    const tr = document.createElement('tr');
                    const targetDate = p.Target_End_Date ? p.Target_End_Date : 'Not set';

                    tr.innerHTML = `
                        <td>${p.Opp_Name}</td>
                        <td><span style="font-family: monospace; font-size: 0.8rem;">${p.Survey_ID}</span></td>
                        <td>
                            ${targetDate}
                            <button class="edit-date-btn" data-id="${p.Survey_ID}" data-date="${p.Target_End_Date || ''}" style="background: none; border: none; color: var(--accent); margin-left: 8px; cursor: pointer; font-size: 0.8rem;">
                                Edit
                            </button>
                        </td>
                        <td><span class="quota-status status-complete">Active</span></td>
                        <td>
                            <button class="toggle-btn" data-id="${p.Survey_ID}" style="background: none; border: none; color: var(--warning); cursor: pointer;">
                                Disable
                            </button>
                        </td>
                    `;
                    tbodyActive.appendChild(tr);
                });
            }

            // Render Inactive
            tbodyInactive.innerHTML = '';
            if (inactiveProjects.length === 0) {
                tbodyInactive.innerHTML = '<tr><td colspan="4" style="text-align: center; color: var(--text-secondary);">No inactive projects</td></tr>';
            } else {
                const timeAgo = (dateStr) => {
                    if (!dateStr) return 'Unknown';
                    const diff = (new Date() - new Date(dateStr)) / 1000;
                    if (diff < 3600) return Math.floor(diff / 60) + 'm ago';
                    if (diff < 86400) return Math.floor(diff / 3600) + 'h ago';
                    return Math.floor(diff / 86400) + 'd ago';
                };

                inactiveProjects.forEach(p => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${p.Opp_Name}</td>
                        <td><span style="font-family: monospace; font-size: 0.8rem;">${p.Survey_ID}</span></td>
                        <td>${timeAgo(p.Deactivated_At)}</td>
                        <td>
                            <button class="toggle-btn" data-id="${p.Survey_ID}" style="background: none; border: none; color: var(--success); cursor: pointer;">
                                Enable
                            </button>
                        </td>
                    `;
                    tbodyInactive.appendChild(tr);
                });
            }

            document.querySelectorAll('.toggle-btn').forEach(btn => {
                btn.addEventListener('click', (e) => toggleProjectState(e.target.dataset.id, true));
            });
            document.querySelectorAll('.edit-date-btn').forEach(btn => {
                btn.addEventListener('click', (e) => editProjectDate(e.target.dataset.id, e.target.dataset.date));
            });
        } catch (e) { console.error(e); }
    }

    async function editProjectDate(surveyId, currentDate) {
        const newDate = prompt("Enter Target End Date (YYYY-MM-DD) or clear to remove:", currentDate);
        if (newDate === null) return; // Cancelled

        try {
            const res = await fetch(`/api/projects/${surveyId}/edit`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ Target_End_Date: newDate || null })
            });
            if (res.ok) {
                showToast("Target date updated!");
                loadSettingsProjects();
                fetchData();
            } else {
                showToast("Failed to update target date.");
            }
        } catch (e) {
            showToast("Error updating target date.");
        }
    }

    document.getElementById('form-add-project').addEventListener('submit', async (e) => {
        e.preventDefault();
        const payload = {
            Opp_Name: document.getElementById('add-opp').value,
            Survey_ID: document.getElementById('add-survey').value,
            Data_Center_ID: document.getElementById('add-datacenter').value,
            Qualtrics_API_Token: document.getElementById('add-token').value,
            Target_End_Date: document.getElementById('add-target-date').value || null
        };

        try {
            const res = await fetch('/api/projects', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (res.ok) {
                showToast("Project Added Successfully");
                e.target.reset();
                loadSettingsProjects();
                fetchData();
            } else {
                showToast("Failed to add project.");
            }
        } catch (e) { showToast("Error adding project"); }
    });

    async function toggleProjectState(surveyId, fromSettings = false) {
        try {
            await fetch(`/api/projects/${surveyId}/toggle`, { method: 'POST' });
            showToast("Project toggled successfully");
            if (fromSettings) loadSettingsProjects();
            else projectModal.classList.add('hidden');
            fetchData();
        } catch (e) { showToast("Failed to toggle project"); }
    }

    // Interactions
    document.getElementById('btn-refresh').addEventListener('click', async (e) => {
        e.preventDefault();
        showToast("Manually syncing Qualtrics data...");
        await fetchData(true);
        showToast("Data synced successfully!");
    });

    // Initial load
    fetchData();

    // Auto refresh every 5 minutes
    setInterval(() => fetchData(), 5 * 60 * 1000);


    // ==========================================
    // ==========================================
    // Project Status Summary Panel
    // ==========================================
    async function fetchSummary() {
        const container = document.getElementById('summary-content');
        container.innerHTML = '<p class="summary-placeholder">Generating project status summary... this may take a moment.</p>';
        try {
            const res = await fetch('/api/summary');
            const data = await res.json();
            if (data.summary) {
                container.innerHTML = `<p>${data.summary}</p>`;
            } else {
                container.innerHTML = '<p class="summary-placeholder">Unable to generate summary.</p>';
            }
        } catch (err) {
            container.innerHTML = '<p class="summary-placeholder" style="color: var(--danger);">Error fetching summary.</p>';
        }
    }

    document.getElementById('btn-refresh-summary').addEventListener('click', (e) => {
        e.preventDefault();
        fetchSummary();
    });


    // ==========================================
    // Vendor Email Modal
    // ==========================================
    let vendorEmailCurrentProject = null;

    function openVendorEmailModal(project) {
        vendorEmailCurrentProject = project;
        // Reset to step 1
        document.getElementById('vendor-email-step-1').classList.remove('hidden');
        document.getElementById('vendor-email-step-custom').classList.add('hidden');
        document.getElementById('vendor-email-result').classList.add('hidden');
        vendorEmailModal.classList.remove('hidden');
    }

    // Base template button
    document.getElementById('btn-vendor-base').addEventListener('click', async () => {
        generateVendorEmail("base");
    });
    // Custom template button - show quota checkboxes
    document.getElementById('btn-vendor-custom').addEventListener('click', () => {
        if (!currentDetailedProject) return;
        document.getElementById('vendor-email-step-1').classList.add('hidden');
        document.getElementById('vendor-email-step-custom').classList.remove('hidden');

        const container = document.getElementById('vendor-quota-checkboxes');
        container.innerHTML = '';

        currentDetailedProject.Quotas.forEach((q, idx) => {
            if (q.Status === 'Complete') return;
            const item = document.createElement('div');
            item.className = 'quota-checkbox-item';
            item.innerHTML = `
                <input type="checkbox" id="vendor-q-${idx}" value="${q.Name}">
                <label for="vendor-q-${idx}">${q.Name}</label>
                <span class="quota-fill-info">${q.Filled} / ${q.Target}</span>
            `;
            container.appendChild(item);
        });
    });

    // Generate custom email from selected quotas
    document.getElementById('btn-vendor-generate-custom').addEventListener('click', async () => {
        const selected = [];
        document.querySelectorAll('#vendor-quota-checkboxes input[type="checkbox"]:checked').forEach(cb => {
            selected.push(cb.value);
        });

        if (selected.length === 0) {
            showToast('Please select at least one quota.');
            return;
        }
        generateVendorEmail("custom", selected);
    });

    async function generateVendorEmail(templateType, customQuotas = []) {
        if (!currentDetailedProject) return;
        document.getElementById('vendor-email-step-1').classList.add('hidden');
        document.getElementById('vendor-email-step-custom').classList.add('hidden');
        document.getElementById('vendor-email-result').classList.remove('hidden');
        document.getElementById('vendor-email-text').value = 'Generating email... please wait.';

        const payload = {
            survey_id: currentDetailedProject.Survey_ID,
            template_type: templateType
        };
        if (templateType === 'custom') payload.selected_quotas = customQuotas;

        try {
            const res = await fetch('/api/vendor-email', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            document.getElementById('vendor-email-text').value = data.email || 'Error generating email.';
        } catch (err) {
            document.getElementById('vendor-email-text').value = 'Error: ' + err.message;
        }
    }

    // Copy to clipboard
    document.getElementById('btn-copy-email').addEventListener('click', () => {
        const textarea = document.getElementById('vendor-email-text');
        textarea.select();
        navigator.clipboard.writeText(textarea.value).then(() => {
            showToast('Email copied to clipboard!');
        });
    });

    // Back button in vendor email result
    document.getElementById('btn-vendor-back').addEventListener('click', () => {
        document.getElementById('vendor-email-result').classList.add('hidden');
        document.getElementById('vendor-email-step-1').classList.remove('hidden');
    });

    // --- Client Update Handlers --- //
    const clientSinceDate = document.getElementById('client-update-since-date');
    const clientStep1 = document.getElementById('client-update-step-1');
    const clientResult = document.getElementById('client-update-result');
    const clientEmailText = document.getElementById('client-update-text');

    function openClientUpdateModal(project) {
        currentDetailedProject = project;

        // Default to exactly 7 days ago
        const date = new Date();
        date.setDate(date.getDate() - 7);
        clientSinceDate.value = date.toISOString().split('T')[0];

        clientStep1.classList.remove('hidden');
        clientResult.classList.add('hidden');
        clientUpdateModal.classList.remove('hidden');
    }

    async function generateClientUpdate(templateType) {
        const sinceDateValue = clientSinceDate.value;
        if (!sinceDateValue) {
            showToast("Please select a valid date.");
            return;
        }

        clientStep1.classList.add('hidden');
        clientResult.classList.remove('hidden');
        clientEmailText.value = "Generating update...";

        try {
            const res = await fetch('/api/client-update', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    survey_id: currentDetailedProject.Survey_ID,
                    template_type: templateType,
                    since_date: sinceDateValue
                })
            });
            const data = await res.json();
            clientEmailText.value = data.email || data.error;
        } catch (e) {
            clientEmailText.value = "Error generating client update.";
        }
    }

    document.getElementById('btn-client-brief').addEventListener('click', () => generateClientUpdate("brief"));
    document.getElementById('btn-client-detailed').addEventListener('click', () => generateClientUpdate("detailed"));

    document.getElementById('btn-copy-client-update').addEventListener('click', () => {
        navigator.clipboard.writeText(clientEmailText.value);
        showToast("Client update copied to clipboard!");
    });

    document.getElementById('btn-client-back').addEventListener('click', () => {
        openClientUpdateModal(currentDetailedProject);
    });

});

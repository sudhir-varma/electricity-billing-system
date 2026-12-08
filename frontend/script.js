(() => {
    // Automatically point to FastAPI at port 8000 if opened via file:// or another dev port (e.g. 5500)
    const isDirectBackend =
        window.location.protocol.startsWith("http") &&
        (window.location.port === "8000" || window.location.port === "");
    const API_BASE = isDirectBackend ? "" : "http://127.0.0.1:8000";

    const state = {
        adminToken: localStorage.getItem("powergrid_admin_token") || null,
        tariff: {
            rate_per_unit: 4.5,
            fixed_charge: 50.0,
            gst_percent: 18.0,
            penalty_percent: 20.0,
        },
        // Customer Module State
        custConsumer: null,
        custBills: [],
        custSelectedBill: null,
        // Admin Module State
        admConsumer: null,
        admBills: [],
    };

    const $ = (id) => document.getElementById(id);

    /**
     * Displays a status toast banner across the top of the portal.
     */
    function notify(message, type = "error") {
        const banner = $("toastBanner");
        banner.textContent = message;
        banner.className = `toast ${type}`;
    }

    function clearNotify() {
        const banner = $("toastBanner");
        banner.className = "toast hidden";
        banner.textContent = "";
    }

    function formatCurrency(val) {
        return `₹${Number(val || 0).toFixed(2)}`;
    }

    function formatDateTime(isoStr) {
        if (!isoStr) return "-";
        return new Date(isoStr).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
    }

    function buildLedgerHTML(rows) {
        return rows
            .map(([label, value, cls = ""]) => `<div class="ledger-row ${cls}"><span>${label}</span><strong>${value}</strong></div>`)
            .join("");
    }

    /**
     * Unified HTTP client that attaches the Admin Bearer token when available.
     */
    async function apiFetch(path, options = {}, useAdminAuth = false) {
        const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
        if (useAdminAuth && state.adminToken) {
            headers.Authorization = `Bearer ${state.adminToken}`;
        }

        const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
        const data = await res.json();

        if (!res.ok) {
            if (res.status === 401 && useAdminAuth) {
                logoutAdmin(false);
            }
            const detail = Array.isArray(data.detail)
                ? data.detail.map((d) => d.msg).join(", ")
                : data.detail || data.error || "Request failed.";
            throw new Error(detail);
        }
        return data;
    }

    /**
     * Loads the active tariff settings from the backend and updates the header ticker.
     */
    async function syncActiveTariff() {
        try {
            const cfg = await apiFetch("/api/tariff");
            state.tariff = cfg;
            $("tariffTicker").textContent = `Tariff: ₹${Number(cfg.rate_per_unit).toFixed(2)}/unit · GST ${Number(cfg.gst_percent)}%`;

            // Populate Admin Tariff Form
            $("cfgRate").value = Number(cfg.rate_per_unit).toFixed(2);
            $("cfgFixed").value = Number(cfg.fixed_charge).toFixed(2);
            $("cfgGst").value = Number(cfg.gst_percent).toFixed(1);
            $("cfgPenalty").value = Number(cfg.penalty_percent).toFixed(1);
            updateAdminBillPreview();
        } catch {
            $("tariffTicker").textContent = "Backend Offline";
        }
    }

    // =========================================================================
    // ROLE SWITCHING & RBAC SESSION MANAGEMENT
    // =========================================================================

    function switchTopModule(moduleName) {
        clearNotify();
        document.querySelectorAll(".role-btn").forEach((btn) => {
            btn.classList.toggle("active", btn.dataset.module === moduleName);
        });
        $("module-customer").classList.toggle("hidden", moduleName !== "customer");
        $("module-admin").classList.toggle("hidden", moduleName !== "admin");

        if (moduleName === "admin") {
            refreshAdminAuthView();
        }
    }

    async function refreshAdminAuthView() {
        if (!state.adminToken) {
            $("admin-login-gate").classList.remove("hidden");
            $("admin-workspace").classList.add("hidden");
            $("adminLogoutBtn").classList.add("hidden");
            return;
        }

        try {
            await apiFetch("/api/auth/verify", {}, true);
            $("admin-login-gate").classList.add("hidden");
            $("admin-workspace").classList.remove("hidden");
            $("adminLogoutBtn").classList.remove("hidden");
            loadAdminDashboard();
            loadAdminDirectory();
        } catch {
            logoutAdmin(false);
        }
    }

    async function handleAdminLogin(e) {
        e.preventDefault();
        clearNotify();
        try {
            const data = await apiFetch("/api/auth/login", {
                method: "POST",
                body: JSON.stringify({
                    username: $("adminUser").value,
                    password: $("adminPass").value,
                }),
            });
            state.adminToken = data.access_token;
            localStorage.setItem("powergrid_admin_token", data.access_token);
            notify("Signed in to Admin Console.", "success");
            refreshAdminAuthView();
        } catch (err) {
            notify(err.message, "error");
        }
    }

    function logoutAdmin(showMessage = true) {
        state.adminToken = null;
        localStorage.removeItem("powergrid_admin_token");
        $("admin-login-gate").classList.remove("hidden");
        $("admin-workspace").classList.add("hidden");
        $("adminLogoutBtn").classList.add("hidden");
        if (showMessage) {
            notify("Signed out of Admin Console.", "success");
        }
    }

    // =========================================================================
    // MODULE 1: CUSTOMER SELF-SERVICE PORTAL
    // =========================================================================

    function showCustomerPane(paneId) {
        ["cust-empty", "cust-bill", "cust-success", "cust-invoice"].forEach((id) => {
            $(id).classList.toggle("hidden", id !== paneId);
        });
    }

    /**
     * Fetches consumer profile and billing statements by Service Number.
     */
    async function customerLookup(e) {
        if (e) e.preventDefault();
        const serviceNo = $("custServiceInput").value.trim().toUpperCase();
        if (!serviceNo) return;
        clearNotify();

        try {
            const res = await apiFetch(`/api/get-consumer?service_number=${encodeURIComponent(serviceNo)}`);
            if (!res.success || !res.consumer) {
                state.custConsumer = null;
                state.custBills = [];
                state.custSelectedBill = null;
                $("custProfileCard").classList.add("hidden");
                $("custHistorySection").classList.add("hidden");
                showCustomerPane("cust-empty");
                notify(res.error || "Service Number not found.", "error");
                return;
            }

            state.custConsumer = res.consumer;
            state.custBills = res.bills || [];

            $("custName").textContent = res.consumer.consumer_name;
            $("custAddress").textContent = res.consumer.address;
            $("custServiceTag").textContent = res.consumer.service_number;
            $("custCategory").textContent = res.consumer.meter_category;
            $("custPhone").textContent = res.consumer.phone_number;
            $("custSince").textContent = res.consumer.service_start_date;
            $("custProfileCard").classList.remove("hidden");

            renderCustomerBillList();

            if (res.has_bill && res.latest_bill) {
                selectCustomerBill(res.latest_bill);
            } else {
                state.custSelectedBill = null;
                showCustomerPane("cust-empty");
                notify("No bills have been generated for this Service Number yet.", "error");
            }
        } catch (err) {
            notify(err.message, "error");
        }
    }

    /**
     * Renders the consumer's bill list, flagging older unpaid bills whose payment is locked.
     */
    function renderCustomerBillList() {
        const listEl = $("custBillList");
        $("custBillCount").textContent = `${state.custBills.length} statement${state.custBills.length === 1 ? "" : "s"}`;

        if (!state.custBills.length) {
            $("custHistorySection").classList.add("hidden");
            return;
        }

        $("custHistorySection").classList.remove("hidden");
        listEl.innerHTML = state.custBills
            .map((b) => {
                const activeCls = state.custSelectedBill && state.custSelectedBill.id === b.id ? "active" : "";
                let pillClass = b.status.toLowerCase();
                let pillLabel = b.status.toUpperCase();

                if (b.status === "Unpaid" && !b.can_pay_directly) {
                    pillClass = "locked";
                    pillLabel = "CARRIED FORWARD";
                }

                return `
                    <div class="history-item ${activeCls}" data-bill-id="${b.id}">
                        <div>
                            <div class="dir-title">${b.billing_month} (${b.bill_number})</div>
                            <div class="dir-sub">${b.units_consumed} kWh · Due ${b.due_date}</div>
                        </div>
                        <div style="text-align:right">
                            <div class="dir-title">${formatCurrency(b.total_amount)}</div>
                            <span class="status-pill ${pillClass}">${pillLabel}</span>
                        </div>
                    </div>
                `;
            })
            .join("");

        listEl.querySelectorAll(".history-item").forEach((el) => {
            el.addEventListener("click", () => {
                const bill = state.custBills.find((item) => item.id === Number(el.dataset.billId));
                if (bill) selectCustomerBill(bill);
            });
        });
    }

    /**
     * Displays the selected bill statement and enforces the payment lock on older unpaid bills.
     */
    function selectCustomerBill(bill) {
        state.custSelectedBill = bill;
        renderCustomerBillList();

        $("stmtTitle").textContent = `${bill.billing_month} Statement`;
        $("stmtSubtitle").textContent = `${bill.bill_number} · Issued ${bill.issue_date}`;

        const badge = $("stmtBadge");
        if (bill.status === "Unpaid" && !bill.can_pay_directly) {
            badge.textContent = "CARRIED FORWARD";
            badge.className = "status-pill locked";
        } else {
            badge.textContent = bill.status.toUpperCase();
            badge.className = `status-pill ${bill.status.toLowerCase()}`;
        }

        const rows = [
            ["Consumer Name", `${bill.consumer.consumer_name} (${bill.consumer.service_number})`],
            ["Units Consumed", `${bill.units_consumed} kWh @ ${formatCurrency(bill.rate_per_unit)}/unit`],
            ["Energy + Fixed Charge", formatCurrency(bill.base_amount)],
            ["GST", formatCurrency(bill.gst_amount)],
        ];

        if (Number(bill.previous_due) > 0) {
            rows.push(["Previous Unpaid Balance", formatCurrency(bill.previous_due), "danger"]);
        }
        if (Number(bill.penalty_amount) > 0) {
            rows.push(["Overdue Late Penalty", formatCurrency(bill.penalty_amount), "danger"]);
        }

        rows.push(["Total Bill Amount", formatCurrency(bill.total_amount), "grand"]);
        rows.push(["Due Date", bill.due_date]);

        $("stmtLedger").innerHTML = buildLedgerHTML(rows);

        // Enforce rule: if previous bill is unpaid after a new bill is generated, hide Pay and show note
        const lockBox = $("lockedBillNote");
        const payBox = $("paymentControls");
        const receiptBtn = $("custReceiptBtn");

        if (bill.status === "Unpaid" && !bill.can_pay_directly) {
            $("lockedBillNoteText").textContent =
                bill.payment_lock_note ||
                "Please pay the complete bill including this month's charges in the current bill.";
            lockBox.classList.remove("hidden");
            payBox.classList.add("hidden");
            receiptBtn.classList.add("hidden");
        } else if (bill.status === "Unpaid" && bill.can_pay_directly) {
            lockBox.classList.add("hidden");
            payBox.classList.remove("hidden");
            $("custPayBtn").textContent = `Pay Complete Bill (${formatCurrency(bill.total_amount)})`;
            receiptBtn.classList.add("hidden");
        } else {
            lockBox.classList.add("hidden");
            payBox.classList.add("hidden");
            receiptBtn.classList.remove("hidden");
        }

        showCustomerPane("cust-bill");
    }

    /**
     * Settles the current bill (and any consolidated prior unpaid bills) for the customer.
     */
    async function handleCustomerPayment() {
        const bill = state.custSelectedBill;
        if (!bill || !bill.can_pay_directly) return;
        clearNotify();

        try {
            const paid = await apiFetch(`/api/bills/${bill.id}/pay`, {
                method: "POST",
                body: JSON.stringify({ payment_mode: $("paymentModeSelect").value }),
            });

            // Re-fetch consumer bills so consolidated older bills reflect "Settled"
            await customerLookup();

            $("custSuccessLedger").innerHTML = buildLedgerHTML([
                ["Transaction ID", paid.transaction_id],
                ["Bill Number", paid.bill_number],
                ["Payment Mode", paid.payment_mode || "Online"],
                ["Total Paid", formatCurrency(paid.total_amount), "grand"],
                ["Paid Timestamp", formatDateTime(paid.payment_date)],
            ]);
            showCustomerPane("cust-success");
        } catch (err) {
            notify(err.message, "error");
        }
    }

    function openCustomerInvoice() {
        const bill = state.custSelectedBill;
        if (!bill) return;

        const top = buildLedgerHTML([
            ["Service Number", bill.consumer.service_number],
            ["Consumer Name", bill.consumer.consumer_name],
            ["Category", bill.consumer.meter_category],
            ["Bill Number", bill.bill_number],
            ["Billing Cycle", bill.billing_month],
            ["Units Consumed", `${bill.units_consumed} kWh`],
        ]);
        const charges = buildLedgerHTML([
            ["Base Charge (incl. Fixed)", formatCurrency(bill.base_amount)],
            ["GST", formatCurrency(bill.gst_amount)],
            ["Previous Unpaid Carried Forward", formatCurrency(bill.previous_due)],
            ["Overdue Penalty", formatCurrency(bill.penalty_amount)],
        ]);
        const footer = buildLedgerHTML([
            ["Total Amount", formatCurrency(bill.total_amount), "grand"],
            ["Status", bill.status.toUpperCase()],
            ["Payment Mode", bill.payment_mode || "-"],
            ["Transaction ID", bill.transaction_id || "-"],
            ["Date & Time", formatDateTime(bill.payment_date)],
        ]);

        $("custReceiptLedger").innerHTML = `${top}<div class="receipt-divider"></div>${charges}<div class="receipt-divider"></div>${footer}`;
        showCustomerPane("cust-invoice");
    }

    // =========================================================================
    // MODULE 2: ADMIN CONSOLE (Tariff, Bill Generation, Consumer Onboarding)
    // =========================================================================

    function switchAdminSubtab(subtab) {
        clearNotify();
        document.querySelectorAll(".subtab-btn").forEach((btn) => {
            btn.classList.toggle("active", btn.dataset.admintab === subtab);
        });
        ["billing", "tariff", "consumers"].forEach((name) => {
            $(`admintab-${name}`).classList.toggle("hidden", name !== subtab);
        });
    }

    async function loadAdminDashboard() {
        try {
            const stats = await apiFetch("/api/admin/dashboard", {}, true);
            $("kpiConsumers").textContent = stats.total_consumers;
            $("kpiUnits").textContent = `${stats.total_units_billed} kWh`;
            $("kpiCollected").textContent = formatCurrency(stats.collected_revenue);
            $("kpiPending").textContent = formatCurrency(stats.pending_dues);
        } catch (err) {
            notify(err.message, "error");
        }
    }

    async function handleSaveTariff(e) {
        e.preventDefault();
        clearNotify();
        try {
            const updated = await apiFetch(
                "/api/admin/tariff",
                {
                    method: "PUT",
                    body: JSON.stringify({
                        rate_per_unit: parseFloat($("cfgRate").value),
                        fixed_charge: parseFloat($("cfgFixed").value),
                        gst_percent: parseFloat($("cfgGst").value),
                        penalty_percent: parseFloat($("cfgPenalty").value),
                    }),
                },
                true
            );
            state.tariff = updated;
            await syncActiveTariff();
            notify("Tariff & tax configuration updated successfully.", "success");
        } catch (err) {
            notify(err.message, "error");
        }
    }

    function updateAdminBillPreview() {
        const units = Math.max(0, parseInt($("admUnitsInput").value, 10) || 0);
        const rate = Number(state.tariff.rate_per_unit || 4.5);
        const fixed = Number(state.tariff.fixed_charge || 50);
        const gstPct = Number(state.tariff.gst_percent || 18);

        const energy = units * rate;
        const base = energy + fixed;
        const gst = base * (gstPct / 100);

        let prevDue = 0;
        if (state.admBills.length > 0 && state.admBills[0].status === "Unpaid") {
            prevDue = Number(state.admBills[0].total_amount || 0);
        }

        $("admRateDisplay").textContent = formatCurrency(rate);
        $("admGstDisplay").textContent = gstPct;
        $("admEstEnergy").textContent = energy.toFixed(2);
        $("admEstFixed").textContent = fixed.toFixed(2);
        $("admEstGst").textContent = gst.toFixed(2);
        $("admEstPrevDue").textContent = prevDue.toFixed(2);
        $("admEstTotal").textContent = (base + gst + prevDue).toFixed(2);
    }

    async function adminLookupConsumer(e) {
        if (e) e.preventDefault();
        const serviceNo = $("admServiceInput").value.trim().toUpperCase();
        if (!serviceNo) return;
        clearNotify();

        try {
            const res = await apiFetch(`/api/get-consumer?service_number=${encodeURIComponent(serviceNo)}`);
            if (!res.success || !res.consumer) {
                state.admConsumer = null;
                state.admBills = [];
                $("admConsumerBanner").classList.add("hidden");
                $("admGenerateForm").classList.add("hidden");
                notify(res.error || "Service Number not found.", "error");
                return;
            }

            state.admConsumer = res.consumer;
            state.admBills = res.bills || [];

            $("admProfName").textContent = res.consumer.consumer_name;
            $("admProfAddr").textContent = res.consumer.address;
            $("admProfTag").textContent = res.consumer.service_number;
            $("admConsumerBanner").classList.remove("hidden");

            const warnEl = $("admUnpaidWarning");
            if (state.admBills.length > 0 && state.admBills[0].status === "Unpaid") {
                warnEl.textContent = `Unpaid Balance Alert: ${formatCurrency(state.admBills[0].total_amount)} (${state.admBills[0].bill_number}) will automatically carry forward into the new bill.`;
                warnEl.classList.remove("hidden");
            } else {
                warnEl.classList.add("hidden");
            }

            // Default billing month label
            const nextLabel = new Date().toLocaleString("en-US", { month: "long", year: "numeric" });
            if (!$("admBillingMonth").value) {
                $("admBillingMonth").value = nextLabel;
            }

            $("admGenerateForm").classList.remove("hidden");
            updateAdminBillPreview();
            renderAdminConsumerLedger();
        } catch (err) {
            notify(err.message, "error");
        }
    }

    function renderAdminConsumerLedger() {
        const container = $("admLedgerList");
        $("admHistoryCount").textContent = `${state.admBills.length} bill${state.admBills.length === 1 ? "" : "s"}`;

        if (!state.admBills.length) {
            container.innerHTML = `<div class="empty-state"><p>No bills generated for this consumer yet.</p></div>`;
            return;
        }

        container.innerHTML = state.admBills
            .map((b) => {
                const pillClass = b.status === "Unpaid" && !b.can_pay_directly ? "locked" : b.status.toLowerCase();
                const pillText = b.status === "Unpaid" && !b.can_pay_directly ? "CARRIED FORWARD" : b.status.toUpperCase();
                return `
                    <div class="dir-card">
                        <div>
                            <div class="dir-title">${b.billing_month} · ${b.bill_number}</div>
                            <div class="dir-sub">${b.units_consumed} kWh @ ₹${Number(b.rate_per_unit).toFixed(2)}/unit · Prev Due: ${formatCurrency(b.previous_due)}</div>
                        </div>
                        <div style="text-align:right">
                            <div class="dir-title">${formatCurrency(b.total_amount)}</div>
                            <span class="status-pill ${pillClass}">${pillText}</span>
                        </div>
                    </div>
                `;
            })
            .join("");
    }

    async function handleAdminGenerateBill(e) {
        e.preventDefault();
        if (!state.admConsumer) return;
        clearNotify();

        try {
            const bill = await apiFetch(
                "/api/generate-bill",
                {
                    method: "POST",
                    body: JSON.stringify({
                        service_number: state.admConsumer.service_number,
                        billing_month: $("admBillingMonth").value.trim(),
                        units_consumed: Math.max(0, parseInt($("admUnitsInput").value, 10) || 0),
                    }),
                },
                true
            );

            notify(`Published ${bill.bill_number} (${formatCurrency(bill.total_amount)}).`, "success");
            await adminLookupConsumer();
            loadAdminDashboard();
        } catch (err) {
            notify(err.message, "error");
        }
    }

    async function loadAdminDirectory() {
        try {
            const consumers = await apiFetch("/api/consumers", {}, true);
            $("admConsumerCount").textContent = `${consumers.length} account${consumers.length === 1 ? "" : "s"}`;
            $("admConsumerDirectory").innerHTML = consumers
                .map(
                    (c) => `
                    <div class="dir-card" data-service="${c.service_number}">
                        <div>
                            <div class="dir-title">${c.consumer_name} · ${c.meter_category}</div>
                            <div class="dir-sub">${c.address} · Mobile: ${c.phone_number}</div>
                        </div>
                        <span class="service-tag">${c.service_number}</span>
                    </div>
                `
                )
                .join("");

            $("admConsumerDirectory").querySelectorAll(".dir-card").forEach((card) => {
                card.addEventListener("click", () => {
                    $("admServiceInput").value = card.dataset.service;
                    switchAdminSubtab("billing");
                    adminLookupConsumer();
                });
            });
        } catch (err) {
            notify(err.message, "error");
        }
    }

    async function handleAdminRegisterConsumer(e) {
        e.preventDefault();
        clearNotify();
        try {
            const created = await apiFetch(
                "/api/consumers",
                {
                    method: "POST",
                    body: JSON.stringify({
                        consumer_name: $("regName").value,
                        phone_number: $("regPhone").value,
                        aadhar_number: $("regAadhar").value,
                        meter_category: $("regCategory").value,
                        address: $("regAddress").value,
                    }),
                },
                true
            );
            $("admRegisterForm").reset();
            notify(`Registered ${created.consumer_name} (${created.service_number}).`, "success");
            loadAdminDirectory();
            loadAdminDashboard();
        } catch (err) {
            notify(err.message, "error");
        }
    }

    // =========================================================================
    // EVENT BINDINGS
    // =========================================================================

    document.querySelectorAll(".role-btn").forEach((btn) => {
        btn.addEventListener("click", () => switchTopModule(btn.dataset.module));
    });
    $("adminLogoutBtn").addEventListener("click", () => logoutAdmin(true));
    $("adminLoginForm").addEventListener("submit", handleAdminLogin);

    // Customer Portal Events
    $("custLookupForm").addEventListener("submit", customerLookup);
    $("custDemoBtn").addEventListener("click", () => {
        $("custServiceInput").value = "SERV-101";
        customerLookup();
    });
    $("jumpToLatestBtn").addEventListener("click", () => {
        if (state.custBills.length > 0) {
            selectCustomerBill(state.custBills[0]);
        }
    });
    $("custPayBtn").addEventListener("click", handleCustomerPayment);
    $("custReceiptBtn").addEventListener("click", openCustomerInvoice);
    $("custSuccessReceiptBtn").addEventListener("click", openCustomerInvoice);
    $("custBackToStmtBtn").addEventListener("click", () => {
        if (state.custSelectedBill) selectCustomerBill(state.custSelectedBill);
    });
    $("custCloseInvoiceBtn").addEventListener("click", () => {
        if (state.custSelectedBill) selectCustomerBill(state.custSelectedBill);
    });
    $("custPrintBtn").addEventListener("click", () => window.print());
    $("custClearBtn").addEventListener("click", () => {
        state.custSelectedBill = null;
        renderCustomerBillList();
        showCustomerPane("cust-empty");
    });

    // Admin Console Events
    document.querySelectorAll(".subtab-btn").forEach((btn) => {
        btn.addEventListener("click", () => switchAdminSubtab(btn.dataset.admintab));
    });
    $("admLookupForm").addEventListener("submit", adminLookupConsumer);
    $("admDemoBtn").addEventListener("click", () => {
        $("admServiceInput").value = "SERV-101";
        adminLookupConsumer();
    });
    $("admUnitsInput").addEventListener("input", updateAdminBillPreview);
    $("admGenerateForm").addEventListener("submit", handleAdminGenerateBill);
    $("tariffForm").addEventListener("submit", handleSaveTariff);
    $("admRegisterForm").addEventListener("submit", handleAdminRegisterConsumer);

    // Boot
    syncActiveTariff();
})();

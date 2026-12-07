(function () {
  "use strict";
  const root = document.getElementById("freshtrack-react-dashboard");
  if (!root) return;

  if (!window.React || !window.ReactDOM) {
    root.innerHTML = '<div class="ft-react-fallback"><strong>Dashboard scripts could not load.</strong><p>Check your internet connection so the React runtime can load, then refresh. The existing Django workflows remain available from the navigation.</p></div>';
    return;
  }

  const React = window.React;
  const h = React.createElement;
  const { useEffect, useState } = React;
  const mode = root.dataset.mode || "business";
  const summaryUrl = root.dataset.summaryUrl || "/api/v1/portal/business/";
  const impactUrl = root.dataset.impactUrl || "/api/v1/portal/impact/";
  const csrf = root.dataset.csrf || readCookie("csrftoken");

  function readCookie(name) {
    const prefix = name + "=";
    return document.cookie.split(";").map(function (part) { return part.trim(); }).find(function (part) { return part.indexOf(prefix) === 0; })?.slice(prefix.length) || "";
  }
  function number(value, digits) {
    return new Intl.NumberFormat("en-IN", { maximumFractionDigits: digits == null ? 1 : digits }).format(Number(value || 0));
  }
  function Card(props) {
    return h("article", { className: "ft-kpi-card " + (props.accent || "") },
      h("div", { className: "ft-kpi-label" }, props.label),
      h("div", { className: "ft-kpi-value" }, props.value),
      h("div", { className: "ft-kpi-note" }, props.note || "")
    );
  }
  function Section(props) {
    return h("section", { className: "ft-dashboard-section " + (props.className || "") },
      h("div", { className: "ft-section-head" },
        h("div", null, h("span", { className: "ft-overline" }, props.eyebrow || "FRESHTRACK"), h("h2", null, props.title), props.subtitle ? h("p", null, props.subtitle) : null),
        props.action ? h("a", { className: "ft-text-action", href: props.action.href }, props.action.label + " ↗") : null
      ), props.children
    );
  }
  function BarChart(props) {
    const rows = props.rows || [];
    const max = Math.max(1, ...rows.map(function (row) { return Number(row.value || 0); }));
    if (!rows.length) return h("div", { className: "ft-empty-note" }, "Completed donation data will appear here as handoffs are recorded.");
    return h("div", { className: "ft-bar-chart" }, rows.map(function (row, index) {
      const height = Math.max(4, (Number(row.value || 0) / max) * 100);
      return h("div", { className: "ft-bar-column", key: row.label + index },
        h("div", { className: "ft-bar-value" }, number(row.value, 1)),
        h("div", { className: "ft-bar-track" }, h("div", { className: "ft-bar-fill", style: { height: height + "%" } })),
        h("div", { className: "ft-bar-label" }, row.label)
      );
    }));
  }
  function Loading() { return h("div", { className: "ft-loading" }, h("span", { className: "ft-spinner" }), "Loading workspace insights…"); }
  function ErrorState(props) { return h("div", { className: "ft-react-fallback" }, h("strong", null, "Dashboard data is temporarily unavailable."), h("p", null, props.message || "Refresh the page or use the navigation to continue."), h("button", { className: "ft-inline-button", onClick: props.retry }, "Retry")); }

  function BusinessDashboard() {
    const [data, setData] = useState(null);
    const [error, setError] = useState("");
    const [reload, setReload] = useState(0);
    useEffect(function () {
      let live = true;
      fetch(summaryUrl, { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (response) { if (!response.ok) throw new Error("Could not load business dashboard (" + response.status + ")."); return response.json(); })
        .then(function (payload) { if (live) { setData(payload); setError(""); } })
        .catch(function (err) { if (live) setError(err.message); });
      return function () { live = false; };
    }, [reload]);
    if (error) return h(ErrorState, { message: error, retry: function () { setReload(reload + 1); } });
    if (!data) return h(Loading);
    const s = data.summary || {};
    const impact = data.impact || {};
    return h(React.Fragment, null,
      h("div", { className: "ft-dashboard-topline" }, h("div", null, h("span", { className: "ft-overline" }, "BUSINESS INTELLIGENCE / LIVE WORKSPACE"), h("h2", null, "Operations at a glance"), h("p", null, "Inventory health, redistribution activity and confirmed collections in one view.")), h("div", { className: "ft-live-pill" }, h("i"), " Workspace data")),
      h("div", { className: "ft-kpi-grid" },
        h(Card, { label: "Tracked products", value: number(s.tracked_items, 0), note: "Active inventory records" }),
        h(Card, { label: "Expiring soon", value: number(s.expiring_soon, 0), note: "Inside category alert windows", accent: "amber" }),
        h(Card, { label: "Expired", value: number(s.expired, 0), note: "Review and resolve", accent: "red" }),
        h(Card, { label: "Low stock", value: number(s.low_stock, 0), note: "At or below reorder level", accent: "blue" }),
        h(Card, { label: "Open surplus", value: number(s.active_surplus, 0), note: "Visible to NGO partners", accent: "green" }),
        h(Card, { label: "Awaiting response", value: number(s.requests_waiting, 0), note: "NGO requests to review", accent: "amber" })
      ),
      h("div", { className: "ft-dashboard-columns" },
        h(Section, { title: "Waste-risk distribution", eyebrow: "LATEST AI ASSESSMENTS", subtitle: "Latest saved assessment per item; unknown means the data did not support a score.", action: { href: "/analytics/", label: "Open AI analytics" } },
          data.waste_risk && data.waste_risk.length ? h("div", { className: "ft-risk-list" }, data.waste_risk.map(function (item) { const total = Math.max(1, data.waste_risk.reduce(function (sum, row) { return sum + Number(row.value || 0); }, 0)); return h("div", { className: "ft-risk-row", key: item.key }, h("span", null, item.label), h("div", { className: "ft-risk-track" }, h("div", { className: "ft-risk-fill risk-" + item.key, style: { width: (Number(item.value || 0) / total * 100) + "%" } })), h("strong", null, number(item.value, 0))); })) : h("div", { className: "ft-empty-note" }, "Generate an AI analysis to populate current risk assessments.")),
        h(Section, { title: "Donation tracker", eyebrow: "COMPLETED HANDOFFS", subtitle: "Recent food recovery recorded from your stock.", action: { href: "/surplus/", label: "Manage surplus" } },
          data.donation_tracker && data.donation_tracker.length ? h("div", { className: "ft-stock-list" }, data.donation_tracker.map(function (item) { return h("div", { className: "ft-donation-row", key: item.id }, h("div", null, h("strong", null, item.food), h("small", null, item.recipient + " · " + item.completed_at)), h("span", null, number(item.quantity, 2) + " " + item.unit)); })) : h("div", { className: "ft-empty-note" }, "Completed donations will appear here after a handoff is recorded."))
      ),
      h("div", { className: "ft-dashboard-columns" },
        h(Section, { title: "Inventory health", eyebrow: "EXPIRY & STOCK WATCH", subtitle: "Nearest dated lots from your workspace.", action: { href: "/inventory/", label: "Open inventory" } },
          data.stock_health && data.stock_health.length ? h("div", { className: "ft-stock-list" }, data.stock_health.map(function (item) {
            const stateClass = item.state === "expired" ? "danger" : item.state === "expiring" ? "warning" : "safe";
            return h("div", { className: "ft-stock-row", key: item.name }, h("div", { className: "ft-stock-dot " + stateClass }), h("div", { className: "ft-stock-name" }, h("strong", null, item.name), h("small", null, item.category)), h("div", { className: "ft-stock-qty" }, number(item.quantity, 2) + " " + item.unit), h("span", { className: "ft-stock-status " + stateClass }, item.state.replace("-", " ")));
          })) : h("div", { className: "ft-empty-note" }, "Add inventory to populate your stock-health snapshot.")),
        h(Section, { title: "Next collections", eyebrow: "PICKUP COORDINATION", subtitle: "Upcoming proposed and confirmed appointments.", action: { href: "/pickups/", label: "Open calendar" } },
          data.upcoming_pickups && data.upcoming_pickups.length ? h("div", { className: "ft-appointment-list" }, data.upcoming_pickups.map(function (item) { return h("a", { className: "ft-appointment-row", href: "/pickups/", key: item.id }, h("span", { className: "ft-date-mark" }, "↗"), h("span", { className: "ft-appointment-copy" }, h("strong", null, item.food), h("small", null, "Recipient: " + item.ngo)), h("span", { className: "ft-appointment-time" }, item.starts_at)); })) : h("div", { className: "ft-empty-note" }, "No upcoming pickup appointments. Accepted requests can be scheduled from the pickup calendar."))
      ),
      h(Section, { title: "Recovery contribution", eyebrow: "SUSTAINABILITY SNAPSHOT", subtitle: "Platform-wide estimates for the last 180 days. These are indicators, not audited environmental claims.", action: { href: "/impact/", label: "Full impact report" } },
        h("div", { className: "ft-impact-strip" },
          h(Card, { label: "Food diverted", value: number(impact.food_kg_diverted, 1) + " kg", note: "Recorded in kg / g units" }),
          h(Card, { label: "Estimated meals", value: number(impact.estimated_meals, 0), note: "Planning estimate" }),
          h(Card, { label: "Estimated CO₂e", value: number(impact.estimated_co2e_kg, 1) + " kg", note: "Configurable proxy factor" })
        )
      ),
      h("div", { className: "ft-quick-links" }, h("a", { href: "/analytics/" }, "Demand forecasting ↗"), h("a", { href: "/surplus/" }, "Manage surplus ↗"), h("a", { href: "/impact/" }, "Sustainability report ↗"))
    );
  }

  function NGODashboard() {
    const [data, setData] = useState(null);
    const [error, setError] = useState("");
    const [reload, setReload] = useState(0);
    useEffect(function () {
      let live = true;
      fetch(summaryUrl, { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (response) { if (!response.ok) throw new Error("Could not load NGO dashboard (" + response.status + ")."); return response.json(); })
        .then(function (payload) { if (live) { setData(payload); setError(""); } })
        .catch(function (err) { if (live) setError(err.message); });
      return function () { live = false; };
    }, [reload]);
    if (error) return h(ErrorState, { message: error, retry: function () { setReload(reload + 1); } });
    if (!data) return h(Loading);
    const s = data.summary || {};
    const impact = data.impact || {};
    return h(React.Fragment, null,
      h("div", { className: "ft-dashboard-topline" }, h("div", null, h("span", { className: "ft-overline" }, "RECIPIENT INTELLIGENCE / MATCHED OFFERS"), h("h2", null, "Your recovery opportunities"), h("p", null, "Surplus recommendations ranked against food needs, quantity fit and donor proximity.")), h("a", { className: "ft-primary-link", href: "/ngo/needs/" }, "Manage NGO needs ↗")),
      h("div", { className: "ft-kpi-grid ft-kpi-grid-ngo" },
        h(Card, { label: "Available offers", value: number(s.available_offers, 0), note: "Eligible restaurant listings" }),
        h(Card, { label: "Recommended matches", value: number(s.ranked_matches, 0), note: "Ranked for your workspace", accent: "green" }),
        h(Card, { label: "Open requests", value: number(s.open_requests, 0), note: "Awaiting / accepted", accent: "amber" }),
        h(Card, { label: "Upcoming pickups", value: number(s.upcoming_pickups, 0), note: "Proposed or confirmed", accent: "blue" }),
        h(Card, { label: "Donations received", value: number(s.received_donations, 0), note: "Completed handoffs" }),
        h(Card, { label: "Estimated meal portions", value: number(s.estimated_beneficiary_meals, 0), note: number(s.received_food_kg, 1) + " kg known weight received", accent: "green" }),
        h(Card, { label: "Active food needs", value: number(s.active_needs, 0), note: "Used by the matching engine", accent: "blue" })
      ),
      h(Section, { title: "Recommended food offers", eyebrow: "EXPLAINABLE MATCHING", subtitle: "A score is a decision-support ranking, not an automatic acceptance." },
        data.matches && data.matches.length ? h("div", { className: "ft-match-grid" }, data.matches.map(function (item) {
          return h("article", { className: "ft-match-card", key: item.id },
            h("div", { className: "ft-match-card-head" }, h("span", { className: "ft-category-chip" }, item.category), h("span", { className: "ft-score-badge" }, item.match_score + "% match")),
            h("h3", null, item.food),
            h("p", { className: "ft-match-donor" }, item.donor + " · " + item.pickup_location),
            h("div", { className: "ft-match-quantity" }, number(item.quantity, 2) + " " + item.unit, item.distance_km == null ? " · distance not verified" : " · " + number(item.distance_km, 1) + " km away"),
            h("div", { className: "ft-match-window" }, "Pickup window: " + item.availability_from + " → " + item.availability_until),
            h("ul", { className: "ft-reason-list" }, item.reasons.map(function (reason, index) { return h("li", { key: index }, reason); })),
            h("form", { method: "post", action: item.request_url }, h("input", { type: "hidden", name: "csrfmiddlewaretoken", value: csrf }), h("button", { className: "ft-inline-button", type: "submit" }, "Request pickup →"))
          );
        })) : h("div", { className: "ft-empty-note" }, "No ranked offers yet. Add an NGO food need and workspace coordinates to improve recommendations.")),
      h("div", { className: "ft-dashboard-columns" },
        h(Section, { title: "Pickup calendar", eyebrow: "COLLECTION COORDINATION", subtitle: "Proposed and confirmed pickup appointments.", action: { href: "/pickups/", label: "Open calendar" } },
          data.upcoming_pickups && data.upcoming_pickups.length ? h("div", { className: "ft-appointment-list" }, data.upcoming_pickups.map(function (item) { return h("a", { className: "ft-appointment-row", href: "/pickups/", key: item.id }, h("span", { className: "ft-date-mark" }, "↗"), h("span", { className: "ft-appointment-copy" }, h("strong", null, item.food), h("small", null, "Donor: " + item.donor)), h("span", { className: "ft-appointment-time" }, item.starts_at)); })) : h("div", { className: "ft-empty-note" }, "No scheduled pickups yet. Accepted requests can be scheduled in the shared calendar.")),
        h(Section, { title: "Your organisation profile", eyebrow: "MATCH QUALITY", subtitle: "Accurate location and active food needs improve recommendation relevance." }, h("a", { className: "ft-primary-link", href: "/ngo/needs/" }, "Edit location and needs ↗"))
      ),
      h(Section, { title: "Recent pickup history", eyebrow: "COMPLETED COLLECTIONS", subtitle: "Appointment records marked complete after a handoff.", action: { href: "/pickups/", label: "View pickup history" } },
        data.pickup_history && data.pickup_history.length ? h("div", { className: "ft-stock-list" }, data.pickup_history.map(function (item) { return h("div", { className: "ft-donation-row", key: item.id }, h("div", null, h("strong", null, item.food), h("small", null, "Donor: " + item.donor + " · " + item.completed_at)), h("span", null, number(item.quantity, 2) + " " + item.unit)); })) : h("div", { className: "ft-empty-note" }, "Completed scheduled pickups will appear here. Your received-donation ledger below also includes handoffs completed without a calendar appointment.")
      ),
      h(Section, { title: "Community impact", eyebrow: "RECOVERY NETWORK", subtitle: "Aggregate platform-wide estimates for the last 180 days.", action: { href: "/impact/", label: "View impact report" } },
        h("div", { className: "ft-impact-strip" }, h(Card, { label: "Food diverted", value: number(impact.food_kg_diverted, 1) + " kg", note: "Known weight units" }), h(Card, { label: "Estimated meals", value: number(impact.estimated_meals, 0), note: "Planning estimate" }), h(Card, { label: "CO₂e estimate", value: number(impact.estimated_co2e_kg, 1) + " kg", note: "Illustrative factor" }))
      )
    );
  }

  function ImpactDashboard() {
    const [days, setDays] = useState("180");
    const [data, setData] = useState(null);
    const [error, setError] = useState("");
    const [reload, setReload] = useState(0);
    useEffect(function () {
      let live = true;
      fetch(impactUrl + "?days=" + days, { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (response) { if (!response.ok) throw new Error("Could not load impact report (" + response.status + ")."); return response.json(); })
        .then(function (payload) { if (live) { setData(payload); setError(""); } })
        .catch(function (err) { if (live) setError(err.message); });
      return function () { live = false; };
    }, [days, reload]);
    return h(React.Fragment, null,
      h("div", { className: "ft-dashboard-topline" }, h("div", null, h("span", { className: "ft-overline" }, "SUSTAINABILITY / PLATFORM AGGREGATE"), h("h2", null, "Food recovery impact"), h("p", null, "Verified completed donation records are aggregated across FreshTrack. Environmental and meal equivalents are estimates.")), h("label", { className: "ft-period-select" }, "Reporting window", h("select", { value: days, onChange: function (event) { setDays(event.target.value); } }, h("option", { value: "30" }, "Last 30 days"), h("option", { value: "90" }, "Last 90 days"), h("option", { value: "180" }, "Last 180 days"), h("option", { value: "365" }, "Last 12 months")))),
      error ? h(ErrorState, { message: error, retry: function () { setReload(function (value) { return value + 1; }); } }) : !data ? h(Loading) : h(React.Fragment, null,
        h("div", { className: "ft-kpi-grid" },
          h(Card, { label: "Completed donations", value: number(data.donations_completed, 0), note: "Recorded handoffs" }),
          h(Card, { label: "Food diverted", value: number(data.food_kg_diverted, 1) + " kg", note: "kg / g units only", accent: "green" }),
          h(Card, { label: "Estimated meals", value: number(data.estimated_meals, 0), note: "At configured kg per meal", accent: "amber" }),
          h(Card, { label: "Estimated CO₂e", value: number(data.estimated_co2e_kg, 1) + " kg", note: "Illustrative factor", accent: "blue" }),
          h(Card, { label: "Donor workspaces", value: number(data.participating_donors, 0), note: "With completed donations" }),
          h(Card, { label: "Recipient workspaces", value: number(data.recipient_organizations, 0), note: "With recorded receipts" })
        ),
        h("div", { className: "ft-dashboard-columns" },
          h(Section, { title: "Monthly food recovery", eyebrow: "RECORDED WEIGHT", subtitle: "Completed donation quantities converted from kg and g only." }, h(BarChart, { rows: (data.monthly || []).map(function (row) { return { label: row.label, value: row.food_kg }; }) })),
          h(Section, { title: "Measurement notes", eyebrow: "TRANSPARENCY & LIMITS" }, h("ul", { className: "ft-method-list" }, h("li", null, data.methodology.food_weight), h("li", null, data.methodology.meals), h("li", null, data.methodology.co2e), h("li", null, "The report counts completed handoffs, not listed or requested food. It does not independently verify food consumed or landfill diversion.")))
        ),
        data.unconverted_donations ? h("div", { className: "ft-caveat-banner" }, number(data.unconverted_donations, 0) + " completed donation records use piece, box, pack or volume units and are excluded from the kilogram total until item-specific weights are provided.") : null
      )
    );
  }

  const app = mode === "ngo" ? h(NGODashboard) : mode === "impact" ? h(ImpactDashboard) : h(BusinessDashboard);
  ReactDOM.createRoot(root).render(app);
})();

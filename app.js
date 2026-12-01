(() => {
  const SHORTHAND = [
    [/\br3\b/g, "ryzen 3"],
    [/\br5\b/g, "ryzen 5"],
    [/\br7\b/g, "ryzen 7"],
    [/\br9\b/g, "ryzen 9"],
    [/\b(\d{3,4})(ti|super|xt|xtx|gre)\b/g, "$1 $2"],
    [/\b(gtx|rtx|rx|gt|mx)(\d{3,4})\b/g, "$1 $2"],
    [/\bintel\s+hd\b/g, "hd graphics"],
    [/\bintel\s+uhd\b/g, "uhd graphics"],
  ];

  const DEFAULT_PACKAGES = [
    { label: "500 GB", usable_gb: 465, price_rm: "109" },
  ];

  const state = {
    isDesktop: false,
    config: {
      shop_name: "Plugnplay.MY",
      shop_tagline: "Hard Disk Game 500GB Plug & Play (RM 109) — Semak Spec PC Sebelum Beli",
      whatsapp_number: "601112193880",
      games_url: "",
      default_hdd_gb: 500,
      hdd_packages: DEFAULT_PACKAGES,
      whatsapp_note: "Terima kasih! Hantar laporan ini ke WhatsApp Plugnplay.MY (011-12193880) untuk pengesahan order.",
    },
    cpus: [],
    gpus: [],
    games: [],
    catalogSource: "local",
    detectedSpec: null,
    activeMode: "manual",
    activeSpec: {
      cpuName: "Intel Core i5-10400F",
      cpuScore: 12300,
      gpuName: "NVIDIA GeForce GTX 1650",
      gpuScore: 7850,
      ramGb: 16,
      vramGb: 4,
    },
    statusFilter: "all",
    genreFilter: "all",
    sortBy: "status",
    searchQuery: "",
    selectedIds: new Set(),
    hddUsableGb: 465,
    suggestIteration: 0,
  };

  const el = (id) => document.getElementById(id);

  function formatGb(val) {
    return Number(val || 0).toFixed(2).replace(/\.00$/, "");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const t = el("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.add("hidden"), 2800);
  }

  function normalizeQuery(text) {
    let s = String(text || "").toLowerCase().trim().replace(/[-_]/g, " ");
    for (const [pat, repl] of SHORTHAND) {
      s = s.replace(pat, repl);
    }
    return s.replace(/\s+/g, " ").trim();
  }

  function tokenize(text) {
    return text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  }

  function searchHardware(query, items, limit = 12) {
    const normQ = normalizeQuery(query);
    if (!normQ) return items.slice(0, limit);
    const qTokens = tokenize(normQ);
    if (!qTokens.length) return items.slice(0, limit);

    const wantsLaptop = qTokens.some((t) => t === "laptop" || t === "mobile" || t === "max");
    const scored = [];

    for (const item of items) {
      const nameLow = item.name.toLowerCase();
      const nameNorm = normalizeQuery(nameLow);
      const aliases = (item.aliases || []).join(" ").toLowerCase();
      const haystack = `${nameNorm} ${aliases}`;
      const hTokens = tokenize(haystack);

      let matchedScore = 0;
      let matchedCount = 0;

      for (const qt of qTokens) {
        const hasDigit = /\d/.test(qt);
        if (hTokens.includes(qt)) {
          matchedCount += 1;
          matchedScore += hasDigit ? 35 : 15;
        } else if (hTokens.some((ht) => ht.startsWith(qt))) {
          matchedCount += 1;
          matchedScore += hasDigit ? 22 : 10;
        } else if (haystack.includes(qt)) {
          matchedCount += 1;
          matchedScore += 12;
        }
      }

      if (matchedCount < qTokens.length) continue;

      if (nameNorm.includes(normQ)) matchedScore += 30;
      if (nameNorm === normQ) matchedScore += 50;

      const isLaptop = nameLow.includes("laptop") || nameLow.includes("mobile") || nameLow.includes("max-q");
      if (!wantsLaptop && isLaptop) matchedScore -= 6;
      else if (wantsLaptop && isLaptop) matchedScore += 12;

      matchedScore -= nameLow.length * 0.05;
      scored.push([matchedScore, item]);
    }

    scored.sort((a, b) => (b[0] - a[0]) || (b[1].score - a[1].score));
    return scored.slice(0, limit).map((pair) => pair[1]);
  }

  function getTierLabel(cpuScore, gpuScore, ramGb) {
    if (gpuScore >= 17000 && cpuScore >= 16000 && ramGb >= 16) {
      return "High-End Gaming (AAA Lancar)";
    }
    if (gpuScore >= 9500 && cpuScore >= 10000 && ramGb >= 16) {
      return "Mid Gaming (Kebanyakan Game Lepas)";
    }
    if (gpuScore >= 4500 && cpuScore >= 5500 && ramGb >= 8) {
      return "Entry Gaming (Game Sederhana / Low-Med)";
    }
    return "Office / Ringan (Sesuai Game Ringan)";
  }

  function evaluateGame(spec, game) {
    const rec = game.rec;
    const min = game.min;
    const recOk =
      spec.cpuScore >= rec.cpu_score * 0.94 &&
      spec.gpuScore >= rec.gpu_score * 0.94 &&
      spec.ramGb >= rec.ram_gb &&
      (spec.vramGb <= 0 || spec.vramGb >= (rec.vram_gb || 0));

    if (recOk) {
      const gpuRatio = spec.gpuScore / Math.max(1, rec.gpu_score);
      const cpuRatio = spec.cpuScore / Math.max(1, rec.cpu_score);
      const minRatio = Math.min(gpuRatio, cpuRatio);
      const fpsLabel = minRatio >= 1.25 ? "~60+ FPS • High/Ultra" : "~50-60 FPS • Med/High";
      return { status: "recommended", badge: "✅ Lepas Lancar", fpsLabel, reasons: [] };
    }

    const minReasons = [];
    if (spec.ramGb < min.ram_gb) {
      minReasons.push(`RAM ${spec.ramGb}GB tak cukup (perlu ${min.ram_gb}GB)`);
    }
    if (spec.gpuScore < min.gpu_score * 0.92) {
      minReasons.push("GPU di bawah syarat minimum");
    }
    if (spec.vramGb > 0 && (min.vram_gb || 0) > 0 && spec.vramGb < min.vram_gb) {
      minReasons.push(`VRAM ${spec.vramGb}GB rendah (perlu ${min.vram_gb}GB)`);
    }
    if (spec.cpuScore < min.cpu_score * 0.92) {
      minReasons.push("CPU di bawah syarat minimum");
    }

    if (!minReasons.length) {
      const notes = [];
      if (spec.ramGb < rec.ram_gb) {
        notes.push(`RAM ${spec.ramGb}GB cukup Minimum (Disyorkan ${rec.ram_gb}GB)`);
      }
      if (spec.gpuScore < rec.gpu_score * 0.94) {
        notes.push("Sesuai main pada setting Low / Medium");
      }
      if (!notes.length) {
        notes.push("Lepas syarat minimum (setting Low-Medium)");
      }
      return { status: "minimum", badge: "⚠️ Boleh Main (Low)", fpsLabel: "~30-45 FPS • Low/Med", reasons: notes };
    }

    return { status: "not_supported", badge: "❌ Tak Lepas", fpsLabel: "", reasons: minReasons };
  }

  async function fetchJsonWithTimeout(url, timeoutMs = 5000) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const resp = await fetch(url, { signal: ctrl.signal, cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      return await resp.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function loadCatalogDesktop() {
    try {
      const res = await fetchJsonWithTimeout("/api/games", 15000);
      state.games = (res.data && res.data.games) || [];
      state.catalogSource = res.source || "local";
    } catch (_) {
      const localData = await fetchJsonWithTimeout("data/games.json", 5000);
      state.games = localData.games || [];
      state.catalogSource = "local";
    }
    updateCatalogBadge();
  }

  async function loadCatalogWeb() {
    const url = (state.config.games_url || "").trim();
    if (url) {
      try {
        const onlineData = await fetchJsonWithTimeout(url, 5000);
        if (onlineData && Array.isArray(onlineData.games)) {
          state.games = onlineData.games;
          state.catalogSource = "online";
          try {
            localStorage.setItem("cekgamehdd_games_cache", JSON.stringify(onlineData));
          } catch (_) {}
          updateCatalogBadge();
          return;
        }
      } catch (_) {}

      try {
        const cached = localStorage.getItem("cekgamehdd_games_cache");
        if (cached) {
          const parsed = JSON.parse(cached);
          if (parsed && Array.isArray(parsed.games)) {
            state.games = parsed.games;
            state.catalogSource = "cache";
            updateCatalogBadge();
            return;
          }
        }
      } catch (_) {}
    }

    const localData = await fetchJsonWithTimeout("data/games.json", 5000);
    state.games = localData.games || [];
    state.catalogSource = "local";
    updateCatalogBadge();
  }

  function updateCatalogBadge() {
    const badge = el("catalogBadge");
    if (state.catalogSource === "online") {
      badge.className = "badge badge-online";
      badge.textContent = `● Katalog Online (${state.games.length} Game)`;
    } else if (state.catalogSource === "cache") {
      badge.className = "badge badge-warn";
      badge.textContent = `● Offline Cache (${state.games.length} Game)`;
    } else {
      badge.className = "badge badge-neutral";
      badge.textContent = `● Katalog Lokal (${state.games.length} Game)`;
    }
  }

  function applyBrandingAndPackages() {
    const cfg = state.config || {};
    if (cfg.shop_name) {
      el("shopTitle").textContent = cfg.shop_name;
      document.title = `${cfg.shop_name} — Semak Spec PC & Game Hard Disk`;
    }
    if (cfg.shop_tagline) {
      el("shopTagline").textContent = cfg.shop_tagline;
    }
    const exeUrl = (cfg.exe_download_url || "https://github.com/akiltermizi-glitch/plugnplay-my/releases/latest/download/Plugnplay.MY.exe").trim();
    if (exeUrl) {
      if (el("exeDownloadBtn")) el("exeDownloadBtn").href = exeUrl;
      if (el("headerDownloadExeBtn")) el("headerDownloadExeBtn").href = exeUrl;
    }

    const packages = Array.isArray(cfg.hdd_packages) && cfg.hdd_packages.length ? cfg.hdd_packages : DEFAULT_PACKAGES;
    const hddSelect = el("hddSelect");
    hddSelect.innerHTML = "";
    packages.forEach((pkg, idx) => {
      const opt = document.createElement("option");
      opt.value = String(pkg.usable_gb);
      const pricePart = pkg.price_rm ? ` — RM ${pkg.price_rm}` : "";
      opt.textContent = `${pkg.label} (${pkg.usable_gb} GB boleh guna)${pricePart}`;
      if (idx === 0) {
        state.hddUsableGb = Number(pkg.usable_gb) || 465;
      }
      hddSelect.appendChild(opt);
    });
  }

  function getSelectedPackage() {
    const packages = Array.isArray(state.config.hdd_packages) && state.config.hdd_packages.length
      ? state.config.hdd_packages
      : DEFAULT_PACKAGES;
    return packages.find((p) => Number(p.usable_gb) === Number(state.hddUsableGb)) || packages[0];
  }

  function populateGenres() {
    const select = el("genreFilter");
    const genres = [...new Set(state.games.map((g) => g.genre).filter(Boolean))].sort();
    select.innerHTML = `<option value="all">Semua Genre (${state.games.length})</option>`;
    for (const g of genres) {
      const opt = document.createElement("option");
      opt.value = g;
      opt.textContent = g;
      select.appendChild(opt);
    }
  }

  function renderSpecSummary() {
    const s = state.activeSpec;
    el("sumCpu").textContent = s.cpuName;
    el("sumGpu").textContent = s.gpuName;
    el("sumRam").textContent = `${s.ramGb} GB RAM • ${s.vramGb} GB VRAM`;
    el("sumTier").textContent = getTierLabel(s.cpuScore, s.gpuScore, s.ramGb);
  }

  function getTitleInitials(title) {
    const words = String(title || "GAME").replace(/[^A-Za-z0-9\s]/g, "").split(/\s+/).filter(Boolean);
    return words.slice(0, 3).map((w) => w[0].toUpperCase()).join("") || "PC";
  }

  function renderFallbackCover(container, title, genre) {
    const safeTitle = escapeHtml(getTitleInitials(title));
    const safeGenre = escapeHtml(genre || "PC Game");
    const sizePill = container.querySelector(".size-pill");
    const sizeHtml = sizePill ? sizePill.outerHTML : "";
    container.innerHTML = `
      <div class="poster-fallback">
        <div class="pf-initials">${safeTitle}</div>
        <div class="pf-genre">${safeGenre}</div>
      </div>
      ${sizeHtml}
    `;
  }

  function renderGames() {
    const evaluated = state.games.map((game) => ({
      game,
      evalRes: evaluateGame(state.activeSpec, game),
    }));

    const counts = { all: evaluated.length, recommended: 0, minimum: 0, not_supported: 0 };
    for (const item of evaluated) counts[item.evalRes.status] += 1;

    el("countAll").textContent = counts.all;
    el("countRec").textContent = counts.recommended;
    el("countMin").textContent = counts.minimum;
    el("countNo").textContent = counts.not_supported;

    const q = state.searchQuery.trim().toLowerCase();
    let filtered = evaluated.filter(({ game, evalRes }) => {
      if (state.statusFilter !== "all" && evalRes.status !== state.statusFilter) return false;
      if (state.genreFilter !== "all" && game.genre !== state.genreFilter) return false;
      if (q && !game.title.toLowerCase().includes(q) && !(game.genre || "").toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

    const rank = { recommended: 0, minimum: 1, not_supported: 2 };
    filtered.sort((a, b) => {
      if (state.sortBy === "status") {
        return (rank[a.evalRes.status] - rank[b.evalRes.status]) || a.game.title.localeCompare(b.game.title);
      }
      if (state.sortBy === "size_asc") return a.game.size_gb - b.game.size_gb;
      if (state.sortBy === "size_desc") return b.game.size_gb - a.game.size_gb;
      return a.game.title.localeCompare(b.game.title);
    });

    const grid = el("gamesGrid");
    if (!filtered.length) {
      grid.innerHTML = `<div class="panel" style="grid-column:1/-1;text-align:center;">Tiada game sepadan dengan carian/penapis anda.</div>`;
      return;
    }

    grid.innerHTML = "";
    for (const { game, evalRes } of filtered) {
      const isSelected = state.selectedIds.has(game.id);
      const card = document.createElement("article");
      card.className = `game-card ${isSelected ? "selected" : ""}`;

      const reasonsHtml = evalRes.reasons.length
        ? `<ul class="reason-list">${evalRes.reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}</ul>`
        : "";

      const fpsHtml = evalRes.fpsLabel ? `<span class="fps-pill">${evalRes.fpsLabel}</span>` : "";

      const posterInner = game.image
        ? `<img src="${escapeHtml(game.image)}" alt="${escapeHtml(game.title)}" loading="lazy" />`
        : `<div class="poster-fallback"><div class="pf-initials">${escapeHtml(getTitleInitials(game.title))}</div><div class="pf-genre">${escapeHtml(game.genre || "PC Game")}</div></div>`;

      card.innerHTML = `
        <div class="poster-wrap">
          ${posterInner}
          <span class="size-pill">${formatGb(game.size_gb)} GB</span>
        </div>
        <div class="card-body">
          <div>
            <h3 class="game-title">${escapeHtml(game.title)}</h3>
            <div class="game-meta">${escapeHtml(game.genre || "PC Game")}</div>
            <div class="status-row">
              <span class="status-badge status-${evalRes.status}">${evalRes.badge}</span>
              ${fpsHtml}
            </div>
            ${reasonsHtml}
          </div>

          <div>
            <div class="req-box">
              <div><strong>Min:</strong> ${escapeHtml((game.min && game.min.label) || "-")}</div>
              <div><strong>Rec:</strong> ${escapeHtml((game.rec && game.rec.label) || "-")}</div>
            </div>
            <button class="select-game-btn ${isSelected ? "active" : ""}" style="margin-top:10px;">
              ${isSelected ? "✓ Dipilih dalam HDD" : "+ Pilih untuk HDD"}
            </button>
          </div>
        </div>
      `;

      const img = card.querySelector(".poster-wrap img");
      if (img) {
        img.addEventListener("error", () => {
          renderFallbackCover(card.querySelector(".poster-wrap"), game.title, game.genre);
        });
      }

      card.querySelector(".select-game-btn").addEventListener("click", () => {
        if (state.selectedIds.has(game.id)) {
          state.selectedIds.delete(game.id);
        } else {
          if (evalRes.status === "not_supported") {
            showToast(`Amaran: ${game.title} mungkin tak lepas pada spec ini.`);
          }
          state.selectedIds.add(game.id);
        }
        renderGames();
        renderPlanner();
      });

      grid.appendChild(card);
    }
  }

  function renderPlanner() {
    const selectedGames = state.games.filter((g) => state.selectedIds.has(g.id));
    const totalGb = selectedGames.reduce((sum, g) => sum + (Number(g.size_gb) || 0), 0);
    const maxGb = state.hddUsableGb;
    const pct = Math.min(100, Math.round((totalGb / maxGb) * 100));
    const over = totalGb > maxGb;

    el("selectedCount").textContent = selectedGames.length;
    el("drawerCount").textContent = selectedGames.length;

    const capText = el("capacityText");
    const remaining = maxGb - totalGb;
    capText.textContent = over
      ? `${formatGb(totalGb)} GB / ${maxGb} GB (TERLEBIH ${formatGb(Math.abs(remaining))} GB!)`
      : `${formatGb(totalGb)} GB / ${maxGb} GB digunakan • Baki ${formatGb(remaining)} GB`;
    capText.className = `capacity-text ${over ? "over" : ""}`;

    const bar = el("capacityBar");
    bar.style.width = `${pct}%`;
    bar.className = `progress-fill ${over ? "over" : ""}`;

    const listEl = el("selectedGamesList");
    listEl.innerHTML = "";
    if (!selectedGames.length) {
      listEl.innerHTML = `<span class="muted">Belum ada game dipilih. Klik "+ Pilih untuk HDD" atau tekan "✨ Auto-Cadang Pakej".</span>`;
      return;
    }

    for (const g of selectedGames) {
      const chip = document.createElement("span");
      chip.className = "sel-chip";
      chip.innerHTML = `${escapeHtml(g.title)} (${formatGb(g.size_gb)}GB) <button title="Buang">✕</button>`;
      chip.querySelector("button").addEventListener("click", () => {
        state.selectedIds.delete(g.id);
        renderGames();
        renderPlanner();
      });
      listEl.appendChild(chip);
    }
  }

  function autoSuggestPackage() {
    const maxGb = state.hddUsableGb;
    const evaluated = state.games.map((g) => ({
      game: g,
      evalRes: evaluateGame(state.activeSpec, g),
    }));

    const recPool = evaluated.filter((x) => x.evalRes.status === "recommended").map((x) => x.game);
    const minPool = evaluated.filter((x) => x.evalRes.status === "minimum").map((x) => x.game);

    // Diversify genres via round-robin with rotation based on suggestIteration so clicking again gives fresh combos
    function buildGenreDiverseOrder(list) {
      const byGenre = new Map();
      for (const g of list) {
        const key = g.genre || "Other";
        if (!byGenre.has(key)) byGenre.set(key, []);
        byGenre.get(key).push(g);
      }
      const genres = [...byGenre.keys()];
      if (genres.length > 1 && state.suggestIteration > 0) {
        const shift = state.suggestIteration % genres.length;
        genres.push(...genres.splice(0, shift));
      }
      for (const arr of byGenre.values()) {
        if (state.suggestIteration > 0 && arr.length > 1) {
          const s = state.suggestIteration % arr.length;
          arr.push(...arr.splice(0, s));
        }
      }
      const ordered = [];
      let added = true;
      while (added) {
        added = false;
        for (const gen of genres) {
          const bucket = byGenre.get(gen);
          if (bucket && bucket.length) {
            ordered.push(bucket.shift());
            added = true;
          }
        }
      }
      return ordered;
    }

    const candidates = [...buildGenreDiverseOrder(recPool), ...buildGenreDiverseOrder(minPool)];
    if (!candidates.length) {
      showToast("Tiada game yang lepas untuk spec ini.");
      return;
    }

    state.selectedIds.clear();
    let usedGb = 0;
    for (const g of candidates) {
      const sz = Number(g.size_gb) || 0;
      if (usedGb + sz <= maxGb) {
        state.selectedIds.add(g.id);
        usedGb += sz;
      }
    }
    state.suggestIteration += 1;

    renderGames();
    renderPlanner();
    el("plannerDrawer").classList.remove("hidden");
    showToast(`Auto-Cadang: ${state.selectedIds.size} game dipilih (${formatGb(usedGb)} GB / ${maxGb} GB)`);
  }

  function buildWhatsappReport() {
    const s = state.activeSpec;
    const selectedGames = state.games.filter((g) => state.selectedIds.has(g.id));
    const totalGb = selectedGames.reduce((sum, g) => sum + (Number(g.size_gb) || 0), 0);
    const pkg = getSelectedPackage();
    const pkgPrice = pkg && pkg.price_rm ? ` (RM ${pkg.price_rm})` : "";

    const recCount = state.games.filter((g) => evaluateGame(s, g).status === "recommended").length;
    const minCount = state.games.filter((g) => evaluateGame(s, g).status === "minimum").length;

    const lines = [
      `*ORDER & SEMAK SPEC PC — ${state.config.shop_name || "CekGameHDD"}*`,
      `Mod Semakan: ${state.activeMode === "auto" ? "Auto Scan PC" : "Semak Manual"}`,
      `Pakej Hard Disk: ${pkg ? pkg.label : "500 GB"}${pkgPrice}`,
      "",
      `*Spec PC Customer:*`,
      `• CPU: ${s.cpuName}`,
      `• GPU: ${s.gpuName} (${s.vramGb}GB VRAM)`,
      `• RAM: ${s.ramGb} GB`,
      `• Tahap: ${getTierLabel(s.cpuScore, s.gpuScore, s.ramGb)}`,
      `• Ringkasan Katalog: ${recCount} Lepas Lancar, ${minCount} Boleh (Low)`,
      "",
    ];

    if (selectedGames.length) {
      lines.push(`*Pilihan Game (${selectedGames.length} game | ${formatGb(totalGb)} GB / ${state.hddUsableGb} GB):*`);
      selectedGames.forEach((g, idx) => {
        const res = evaluateGame(s, g);
        lines.push(`${idx + 1}. ${g.title} (${formatGb(g.size_gb)}GB) - ${res.badge}`);
      });
    } else {
      lines.push(`*Pilihan Game:* Belum pilih senarai game (minta cadangan seller)`);
    }

    if (state.config.whatsapp_note) {
      lines.push("", state.config.whatsapp_note);
    }
    lines.push(`© 2026 ${state.config.shop_name || "Plugnplay.MY"}`);
    return lines.join("\n");
  }

  function buildWhatsappUrl(reportText) {
    const digits = String(state.config.whatsapp_number || "").replace(/\D/g, "");
    const encoded = encodeURIComponent(reportText);
    return digits ? `https://wa.me/${digits}?text=${encoded}` : `https://wa.me/?text=${encoded}`;
  }

  async function openWhatsappOrder() {
    const text = buildWhatsappReport();
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {}

    const waUrl = buildWhatsappUrl(text);
    if (state.isDesktop) {
      try {
        await fetchJsonWithTimeout(`/api/open-url?url=${encodeURIComponent(waUrl)}`, 4000);
        showToast("Membuka WhatsApp di browser anda...");
        return;
      } catch (_) {}
    }
    window.open(waUrl, "_blank", "noopener,noreferrer");
  }

  function bindAutocomplete(inputId, dropdownId, hintId, getItems, onSelect, formatMeta) {
    const input = el(inputId);
    const dropdown = el(dropdownId);
    const hint = el(hintId);

    function openMatches() {
      const matches = searchHardware(input.value, getItems(), 10);
      if (!matches.length) {
        dropdown.innerHTML = `<div class="ac-item"><span class="muted">Tiada padanan tepat, cuba taip model ringkas (cth: 1650 / i5 10)</span></div>`;
        dropdown.classList.remove("hidden");
        return;
      }
      dropdown.innerHTML = "";
      for (const item of matches) {
        const row = document.createElement("div");
        row.className = "ac-item";
        row.innerHTML = `<span>${escapeHtml(item.name)}</span><span class="ac-meta">${escapeHtml(formatMeta(item))}</span>`;
        row.addEventListener("mousedown", (e) => {
          e.preventDefault();
          input.value = item.name;
          hint.textContent = `Dipilih • Skor ${item.score}`;
          dropdown.classList.add("hidden");
          onSelect(item);
        });
        dropdown.appendChild(row);
      }
      dropdown.classList.remove("hidden");
    }

    input.addEventListener("focus", openMatches);
    input.addEventListener("input", openMatches);
    input.addEventListener("blur", () => {
      setTimeout(() => dropdown.classList.add("hidden"), 150);
    });
  }

  function switchTab(mode) {
    state.activeMode = mode;
    el("tabAuto").classList.toggle("active", mode === "auto");
    el("tabManual").classList.toggle("active", mode === "manual");
    el("autoPane").classList.toggle("active", mode === "auto");
    el("manualPane").classList.toggle("active", mode === "manual");

    if (mode === "auto" && state.detectedSpec) {
      applyDetectedGpu(Number(el("detectedGpuSelect").value || 0));
    }
  }

  function applyDetectedGpu(gpuIndex) {
    if (!state.detectedSpec) return;
    const d = state.detectedSpec;
    const gpuObj = d.gpus[gpuIndex] || d.gpus[0];
    state.activeSpec = {
      cpuName: (d.cpu_matched && d.cpu_matched.name) || d.cpu_raw,
      cpuScore: (d.cpu_matched && d.cpu_matched.score) || 6000,
      gpuName: (gpuObj.matched && gpuObj.matched.name) || gpuObj.name,
      gpuScore: (gpuObj.matched && gpuObj.matched.score) || 1500,
      ramGb: d.ram_gb || 8,
      vramGb: gpuObj.vram_gb || (gpuObj.matched && gpuObj.matched.vram) || 2,
    };
    renderSpecSummary();
    renderGames();
  }

  async function runAutoScan() {
    el("autoScanNote").textContent = "Sedang mengimbas perkakasan PC anda...";
    try {
      const scan = await fetchJsonWithTimeout("/api/specs", 12000);
      state.detectedSpec = scan;
      const gpus = scan.gpus || [];
      const gpuSel = el("detectedGpuSelect");
      gpuSel.innerHTML = "";
      gpus.forEach((g, idx) => {
        const opt = document.createElement("option");
        opt.value = String(idx);
        opt.textContent = `${g.name} (${g.vram_gb}GB VRAM)${g.is_discrete ? " — Dedikasi" : " — Integrated"}`;
        gpuSel.appendChild(opt);
      });
      el("multiGpuWrap").classList.toggle("hidden", gpus.length <= 1);
      el("autoScanNote").textContent = `Dikesan: ${scan.os} • ${scan.cpu_raw} • ${scan.ram_gb} GB RAM`;
      applyDetectedGpu(0);
    } catch (_) {
      el("autoScanNote").textContent = "Gagal imbas automatik. Sila guna Semak Manual.";
    }
  }

  function setupEvents() {
    el("tabAuto").addEventListener("click", () => switchTab("auto"));
    el("tabManual").addEventListener("click", () => switchTab("manual"));
    el("rescanBtn").addEventListener("click", runAutoScan);
    el("detectedGpuSelect").addEventListener("change", (e) => applyDetectedGpu(Number(e.target.value)));
    el("autoSuggestBtn").addEventListener("click", autoSuggestPackage);

    el("refreshCatalogBtn").addEventListener("click", async () => {
      try {
        if (state.isDesktop) await loadCatalogDesktop();
        else await loadCatalogWeb();
        populateGenres();
        renderGames();
        renderPlanner();
        showToast("Senarai game dikemaskini.");
      } catch (_) {
        showToast("Gagal muat semula katalog.");
      }
    });

    bindAutocomplete(
      "cpuInput",
      "cpuDropdown",
      "cpuSelectedHint",
      () => state.cpus,
      (cpu) => {
        state.activeSpec.cpuName = cpu.name;
        state.activeSpec.cpuScore = cpu.score;
        renderSpecSummary();
        renderGames();
      },
      (c) => `${c.cores || "?"}T • Skor ${c.score}`
    );

    bindAutocomplete(
      "gpuInput",
      "gpuDropdown",
      "gpuSelectedHint",
      () => state.gpus,
      (gpu) => {
        state.activeSpec.gpuName = gpu.name;
        state.activeSpec.gpuScore = gpu.score;
        state.activeSpec.vramGb = gpu.vram || 2;
        el("vramInput").value = String(state.activeSpec.vramGb);
        renderSpecSummary();
        renderGames();
      },
      (g) => `${g.vram}GB • Skor ${g.score}`
    );

    el("vramInput").addEventListener("input", (e) => {
      const val = Math.max(1, Number(e.target.value) || 1);
      state.activeSpec.vramGb = val;
      renderSpecSummary();
      renderGames();
    });

    el("ramPills").querySelectorAll(".pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        el("ramPills").querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.activeSpec.ramGb = Number(btn.dataset.ram);
        renderSpecSummary();
        renderGames();
      });
    });

    el("statusFilters").querySelectorAll(".stat-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        el("statusFilters").querySelectorAll(".stat-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.statusFilter = btn.dataset.status;
        renderGames();
      });
    });

    el("gameSearch").addEventListener("input", (e) => {
      state.searchQuery = e.target.value;
      renderGames();
    });
    el("genreFilter").addEventListener("change", (e) => {
      state.genreFilter = e.target.value;
      renderGames();
    });
    el("sortSelect").addEventListener("change", (e) => {
      state.sortBy = e.target.value;
      renderGames();
    });

    el("hddSelect").addEventListener("change", (e) => {
      state.hddUsableGb = Number(e.target.value);
      renderPlanner();
    });

    el("toggleDrawerBtn").addEventListener("click", () => {
      el("plannerDrawer").classList.toggle("hidden");
    });

    el("clearSelectionBtn").addEventListener("click", () => {
      state.selectedIds.clear();
      renderGames();
      renderPlanner();
    });

    async function copyReport(openModal = true) {
      const text = buildWhatsappReport();
      el("reportTextarea").value = text;
      if (openModal) el("reportModal").classList.remove("hidden");
      try {
        await navigator.clipboard.writeText(text);
        showToast("Laporan berjaya disalin! Paste ke WhatsApp seller.");
      } catch (_) {
        el("reportTextarea").select();
      }
    }

    el("copyWhatsappBtn").addEventListener("click", () => copyReport(true));
    el("sendWhatsappBtn").addEventListener("click", openWhatsappOrder);
    el("modalWhatsappBtn").addEventListener("click", openWhatsappOrder);
    el("modalCopyBtn").addEventListener("click", () => copyReport(false));
    el("closeModalBtn").addEventListener("click", () => el("reportModal").classList.add("hidden"));
    el("modalCloseOk").addEventListener("click", () => el("reportModal").classList.add("hidden"));
  }

  async function init() {
    setupEvents();

    try {
      const health = await fetchJsonWithTimeout("/api/health", 1500);
      state.isDesktop = health && health.mode === "desktop";
    } catch (_) {
      state.isDesktop = false;
    }

    try {
      state.config = await fetchJsonWithTimeout(state.isDesktop ? "/api/config" : "config.json", 3000);
    } catch (_) {}

    applyBrandingAndPackages();

    if (state.isDesktop) {
      const hw = await fetchJsonWithTimeout("/api/hardware", 8000);
      state.cpus = hw.cpus || [];
      state.gpus = hw.gpus || [];
      await loadCatalogDesktop();
      switchTab("auto");
      await runAutoScan();
    } else {
      el("autoDesktopArea").classList.add("hidden");
      el("autoWebNotice").classList.remove("hidden");
      if (el("headerDownloadExeBtn") && (state.config.exe_download_url || "").trim()) {
        el("headerDownloadExeBtn").classList.remove("hidden");
      }
      const [cpus, gpus] = await Promise.all([
        fetchJsonWithTimeout("data/cpus.json", 8000),
        fetchJsonWithTimeout("data/gpus.json", 8000),
      ]);
      state.cpus = cpus;
      state.gpus = gpus;
      await loadCatalogWeb();
      switchTab("manual");
    }

    el("cpuInput").value = state.activeSpec.cpuName;
    el("gpuInput").value = state.activeSpec.gpuName;
    el("vramInput").value = String(state.activeSpec.vramGb);
    el("cpuSelectedHint").textContent = `Default • Skor ${state.activeSpec.cpuScore}`;
    el("gpuSelectedHint").textContent = `Default • Skor ${state.activeSpec.gpuScore}`;

    populateGenres();
    renderSpecSummary();
    renderGames();
    renderPlanner();
  }

  init();
})();

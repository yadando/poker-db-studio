/* ============================================================================
   Poker DB Studio — Frontend Application Logic
   ============================================================================ */

const state = {
  currentPlayerId: 1,
  humanPlayers: [],
  aiPlayers: [],
  variants: [],
  selectedVariantId: 1,
  aiCount: 5,
  activeSession: null,
  activeTab: "play",
  selectedHistorySessionId: null,
  selectedHistoryHandId: null,
  dbSchema: null,
  selectedDbObject: null,
};

const PRESET_QUERIES = [
  {
    label: "トータル戦績ビュー",
    sql: `SELECT display_name, player_type, total_hands, hands_won, win_rate_pct, total_net_profit, vpip_pct, pfr_pct, best_hand_rank
FROM v_player_total_stats
ORDER BY total_net_profit DESC;`,
  },
  {
    label: "ポジション別収支",
    sql: `SELECT position_code, position_name_ja, hands_played, win_rate_pct, vpip_pct, pfr_pct, total_net_profit
FROM v_player_position_stats
WHERE player_id = 1
ORDER BY seat_order;`,
  },
  {
    label: "役別出現ランキング",
    sql: `SELECT hr.rank_name_ja, COUNT(hp.hand_player_id) AS times_made,
       SUM(hp.is_winner) AS wins, SUM(hp.net_profit) AS net_chips
FROM hand_ranks hr
LEFT JOIN hand_players hp ON hp.final_hand_rank_id = hr.hand_rank_id
GROUP BY hr.hand_rank_id
ORDER BY hr.rank_order DESC;`,
  },
  {
    label: "AIスタイル別成績",
    sql: `SELECT a.style_name, p.display_name, v.total_hands, v.win_rate_pct, v.vpip_pct, v.pfr_pct, v.total_net_profit
FROM players p
JOIN ai_styles a ON a.ai_style_id = p.ai_style_id
JOIN v_player_total_stats v ON v.player_id = p.player_id
ORDER BY v.total_net_profit DESC;`,
  },
  {
    label: "チップ取引台帳",
    sql: `SELECT ct.transaction_id, p.display_name, ct.tx_type, ct.amount, ct.balance_after, ct.note, ct.created_at
FROM chip_transactions ct
JOIN players p ON p.player_id = ct.player_id
ORDER BY ct.transaction_id DESC
LIMIT 25;`,
  },
];

// ============================================================================
// Helpers
// ============================================================================
async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString("ja-JP");
}

function fmtSigned(n) {
  const v = Number(n || 0);
  return (v > 0 ? "+" : "") + v.toLocaleString("ja-JP");
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(message, isError = false) {
  const area = document.getElementById("toastArea");
  const el = document.createElement("div");
  el.className = `toast${isError ? " error" : ""}`;
  el.textContent = message;
  area.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s ease";
    setTimeout(() => el.remove(), 260);
  }, 3600);
}

function suitSymbol(suit) {
  return { S: "♠", H: "♥", D: "♦", C: "♣" }[suit] || "";
}

function rankText(rank) {
  return { 11: "J", 12: "Q", 13: "K", 14: "A" }[rank] || String(rank);
}

function renderCardHtml(card, size = "") {
  const sizeClass = size ? ` ${size}` : "";
  if (!card) {
    return `<div class="playing-card slot${sizeClass}"></div>`;
  }
  if (card.hidden) {
    return `<div class="playing-card back${sizeClass}" aria-label="伏せカード"></div>`;
  }
  const isRed = card.suit === "H" || card.suit === "D";
  const r = card.rank ? rankText(card.rank) : (card.label ? card.label.slice(0, -1) : "");
  const s = card.suit ? suitSymbol(card.suit) : (card.label ? card.label.slice(-1) : "");
  return `
    <div class="playing-card${isRed ? " red" : ""}${sizeClass}">
      <div class="card-corner">${escapeHtml(r)}</div>
      <div class="card-center-suit">${escapeHtml(s)}</div>
    </div>
  `;
}

function parseCodeToCard(code) {
  if (!code || code.length < 2) return null;
  const suit = code.slice(-1);
  const rCode = code.slice(0, -1);
  const rankMap = { T: 10, J: 11, Q: 12, K: 13, A: 14 };
  const rank = rankMap[rCode] || Number(rCode);
  return { suit, rank, code };
}

function actionLabelJa(type, amount) {
  const map = {
    POST_SB: `SB (${fmtNum(amount)})`,
    POST_BB: `BB (${fmtNum(amount)})`,
    FOLD: "フォールド",
    CHECK: "チェック",
    CALL: `コール ${fmtNum(amount)}`,
    BET: `ベット ${fmtNum(amount)}`,
    RAISE: `レイズ ${fmtNum(amount)}`,
    ALL_IN: `オールイン ${fmtNum(amount)}`,
  };
  return map[type] || type;
}

// ============================================================================
// Bootstrap & Navigation
// ============================================================================
async function bootstrap() {
  try {
    const data = await api(`/api/bootstrap?player_id=${state.currentPlayerId}`);
    state.humanPlayers = data.human_players;
    state.aiPlayers = data.ai_players;
    state.variants = data.variants;
    state.activeSession = data.active_session;

    if (!state.humanPlayers.some((p) => p.player_id === state.currentPlayerId) && state.humanPlayers.length > 0) {
      state.currentPlayerId = state.humanPlayers[0].player_id;
    }

    const dbS = data.db_summary;
    document.getElementById("dbBadge").textContent =
      `${dbS.table_count} Tables · ${dbS.view_count} Views · SQLite3`;

    renderPlayerSelector();
    renderLobby();
    renderPlayView();
  } catch (err) {
    showToast(`初期化エラー: ${err.message}`, true);
  }
}

function renderPlayerSelector() {
  const sel = document.getElementById("playerSelect");
  sel.innerHTML = state.humanPlayers
    .map(
      (p) =>
        `<option value="${p.player_id}" ${p.player_id === state.currentPlayerId ? "selected" : ""}>${escapeHtml(p.display_name)}</option>`
    )
    .join("");

  const cur = state.humanPlayers.find((p) => p.player_id === state.currentPlayerId);
  if (cur) {
    document.getElementById("headerBankroll").textContent = fmtNum(cur.bankroll);
  }
}

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${tabName}`);
  });

  if (tabName === "stats") loadStatsView();
  if (tabName === "history") loadHistoryView();
  if (tabName === "db") loadDbView();
}

// ============================================================================
// VIEW 1: LOBBY & POKER TABLE
// ============================================================================
function renderLobby() {
  const vList = document.getElementById("variantList");
  vList.innerHTML = state.variants
    .map(
      (v) => `
      <div class="variant-option ${v.variant_id === state.selectedVariantId ? "selected" : ""}" data-variant-id="${v.variant_id}">
        <div class="variant-top">
          <span>${escapeHtml(v.variant_name)}</span>
          <span class="variant-buyin">Buy-in ${fmtNum(v.buy_in)}</span>
        </div>
        <div class="variant-desc">${escapeHtml(v.description)}</div>
      </div>
    `
    )
    .join("");

  vList.querySelectorAll(".variant-option").forEach((el) => {
    el.addEventListener("click", () => {
      state.selectedVariantId = Number(el.dataset.variantId);
      renderLobby();
    });
  });

  renderAiRosterPreview();
}

function renderAiRosterPreview() {
  document.getElementById("aiCountValue").textContent = `${state.aiCount}名`;
  const roster = state.aiPlayers.slice(0, state.aiCount);
  document.getElementById("aiRosterPreview").innerHTML = roster
    .map(
      (ai) => `
      <div class="ai-roster-item">
        <div class="ai-roster-left">
          <span class="avatar-dot" style="background:${escapeHtml(ai.avatar_color)}">${escapeHtml(ai.display_name.slice(0, 1))}</span>
          <div>
            <div style="font-weight:600; font-size:13px;">${escapeHtml(ai.display_name)}</div>
            <div style="font-size:11px; color:var(--text-muted);">${escapeHtml(ai.style_description || "")}</div>
          </div>
        </div>
        <span class="ai-style-badge">${escapeHtml(ai.style_name || "")}</span>
      </div>
    `
    )
    .join("");
}

function renderPlayView() {
  const lobby = document.getElementById("lobbyPanel");
  const ws = document.getElementById("tableWorkspace");
  const s = state.activeSession;

  if (!s) {
    lobby.classList.remove("hidden");
    ws.classList.add("hidden");
    return;
  }

  lobby.classList.add("hidden");
  ws.classList.remove("hidden");

  document.getElementById("metaVariant").textContent = s.variant.variant_name;
  document.getElementById("metaHandNo").textContent = `Hand #${s.hand_number}`;
  document.getElementById("metaStreet").textContent = s.hand_completed ? s.final_street : s.street;
  document.getElementById("potAmount").textContent = fmtNum(s.pot);

  // Community cards (always render 5 slots)
  const ccEl = document.getElementById("communityCards");
  let ccHtml = "";
  for (let i = 0; i < 5; i++) {
    ccHtml += renderCardHtml(s.community_cards[i] || null);
  }
  ccEl.innerHTML = ccHtml;

  // Hand hint for human
  const hintEl = document.getElementById("handHintBadge");
  if (s.human_hand_hint) {
    hintEl.textContent = `現在の役: ${s.human_hand_hint}`;
    hintEl.classList.remove("hidden");
  } else {
    hintEl.classList.add("hidden");
  }

  // Render seats around oval table
  renderSeats(s);

  // Render showdown banner & action bar
  const banner = document.getElementById("showdownBanner");
  const actionBar = document.getElementById("actionBar");
  const rebuyBtn = document.getElementById("btnRebuy");

  if (s.hand_completed) {
    banner.classList.remove("hidden");
    actionBar.classList.add("hidden");
    rebuyBtn.disabled = false;
    document.getElementById("showdownText").textContent = s.showdown_summary || "ハンド終了";
    const humanSeat = s.seats.find((x) => x.player_type === "HUMAN");
    const delta = humanSeat ? humanSeat.net_profit : 0;
    document.getElementById("showdownSub").textContent =
      `あなたの収支: ${fmtSigned(delta)} チップ（Hand ID #${s.hand_id || "-"} をSQLiteに保存済）`;

    if (s.unlocked_achievements && s.unlocked_achievements.length > 0) {
      s.unlocked_achievements.forEach((a) => {
        showToast(`実績解除: ${a.title} — ${a.description}`);
      });
      s.unlocked_achievements = [];
    }
  } else {
    banner.classList.add("hidden");
    actionBar.classList.remove("hidden");
    rebuyBtn.disabled = true;
    renderActionControls(s);
  }

  // Render live action log
  renderLiveActionLog(s.actions || []);
}

function getSeatPositionSlots(totalSeats) {
  // Position 0 is always bottom-center (Human)
  const layouts = {
    2: [0, 3],
    3: [0, 2, 4],
    4: [0, 1, 3, 5],
    5: [0, 1, 2, 4, 5],
    6: [0, 1, 2, 3, 4, 5],
  };
  return layouts[totalSeats] || [0, 1, 2, 3, 4, 5];
}

function renderSeats(session) {
  const layer = document.getElementById("seatsLayer");
  const slots = getSeatPositionSlots(session.seats.length);

  layer.innerHTML = session.seats
    .map((seat, i) => {
      const slot = slots[i];
      const isHuman = seat.player_type === "HUMAN";
      const cardSize = isHuman ? "" : "sm";
      const cardsHtml = (seat.hole_cards || [])
        .map((c) => renderCardHtml(c, cardSize))
        .join("");

      const classes = ["seat-node", `seat-pos-${slot}`];
      if (seat.folded) classes.push("folded");
      if (seat.is_turn) classes.push("is-turn");
      if (seat.is_winner) classes.push("is-winner");

      let statusLine = seat.last_action_text || (seat.ai_style_name || "");
      let statusCls = "seat-status";
      if (session.hand_completed && seat.is_winner) {
        statusLine = `勝利 +${fmtNum(seat.chips_won)}${seat.best_hand_label ? " · " + seat.best_hand_label : ""}`;
        statusCls += " win-text";
      } else if (session.hand_completed && seat.best_hand_label && !seat.folded) {
        statusLine = seat.best_hand_label;
      }

      return `
        <div class="${classes.join(" ")}">
          <div class="seat-cards-row">${cardsHtml}</div>
          <div class="seat-box">
            <div class="seat-header">
              <span class="seat-name">${escapeHtml(seat.display_name)}</span>
              <span class="seat-badges">
                ${seat.is_dealer ? '<span class="dealer-btn" title="ディーラーボタン">D</span>' : ""}
                <span class="pos-tag">${escapeHtml(seat.position_code)}</span>
              </span>
            </div>
            <div class="seat-stack-row">
              <span class="seat-stack">${fmtNum(seat.stack)}</span>
              ${seat.street_bet > 0 ? `<span class="seat-bet">Bet ${fmtNum(seat.street_bet)}</span>` : ""}
            </div>
            <div class="${statusCls}">${escapeHtml(statusLine)}</div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderActionControls(session) {
  const legal = session.legal_actions;
  const prompt = document.getElementById("turnPrompt");
  const btnFold = document.getElementById("btnFold");
  const btnCC = document.getElementById("btnCheckCall");
  const raiseGroup = document.getElementById("raiseGroup");
  const slider = document.getElementById("raiseSlider");
  const input = document.getElementById("raiseInput");
  const btnRaise = document.getElementById("btnRaise");

  if (!session.human_turn || !legal) {
    prompt.textContent = "AIプレイヤーが思考中...";
    btnFold.disabled = true;
    btnCC.disabled = true;
    btnRaise.disabled = true;
    return;
  }

  prompt.textContent = legal.can_check
    ? "あなたのターンです — チェックまたはベットを選択してください"
    : `あなたのターンです — コールには ${fmtNum(legal.call_amount)} チップ必要です`;

  btnFold.disabled = false;
  btnCC.disabled = false;

  if (legal.can_check) {
    btnCC.textContent = "チェック";
    btnCC.dataset.action = "CHECK";
  } else {
    btnCC.textContent = `コール (${fmtNum(legal.call_amount)})`;
    btnCC.dataset.action = "CALL";
  }

  if (legal.can_raise) {
    raiseGroup.classList.remove("hidden");
    btnRaise.disabled = false;
    btnRaise.textContent = legal.raise_label === "BET" ? "ベット" : "レイズ";
    btnRaise.dataset.action = legal.raise_label;
    slider.min = legal.min_raise_to;
    slider.max = legal.max_raise_to;
    slider.step = Math.max(1, session.small_blind);
    const defaultVal = Math.min(legal.max_raise_to, legal.min_raise_to);
    slider.value = defaultVal;
    input.min = legal.min_raise_to;
    input.max = legal.max_raise_to;
    input.value = defaultVal;
  } else {
    raiseGroup.classList.add("hidden");
  }
}

function renderLiveActionLog(actions) {
  const box = document.getElementById("liveActionLog");
  let html = "";
  let lastStreet = "";
  for (const a of actions) {
    if (a.street !== lastStreet) {
      lastStreet = a.street;
      html += `<div class="log-street-sep">${escapeHtml(a.street)}</div>`;
    }
    let actCls = "log-act";
    if (a.action_type === "RAISE" || a.action_type === "BET") actCls += " raise";
    if (a.action_type === "FOLD") actCls += " fold";
    if (a.action_type === "ALL_IN") actCls += " allin";
    html += `
      <div class="log-row">
        <span class="log-actor">${escapeHtml(a.display_name)}</span>
        <span class="${actCls}">${escapeHtml(actionLabelJa(a.action_type, a.amount))}</span>
      </div>
    `;
  }
  box.innerHTML = html || `<p class="empty-hint">アクション履歴なし</p>`;
  box.scrollTop = box.scrollHeight;
}

async function handleStartSession() {
  try {
    const res = await api("/api/sessions", {
      method: "POST",
      body: JSON.stringify({
        player_id: state.currentPlayerId,
        variant_id: state.selectedVariantId,
        ai_count: state.aiCount,
      }),
    });
    state.activeSession = res;
    await refreshPlayerBankroll();
    renderPlayView();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleHumanAction(actionType, amount = null) {
  if (!state.activeSession) return;
  try {
    const res = await api(`/api/sessions/${state.activeSession.session_id}/action`, {
      method: "POST",
      body: JSON.stringify({ action_type: actionType, amount }),
    });
    state.activeSession = res;
    renderPlayView();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleNextHand() {
  if (!state.activeSession) return;
  try {
    const res = await api(`/api/sessions/${state.activeSession.session_id}/next-hand`, {
      method: "POST",
    });
    state.activeSession = res;
    renderPlayView();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleRebuy() {
  if (!state.activeSession) return;
  try {
    const res = await api(`/api/sessions/${state.activeSession.session_id}/rebuy`, {
      method: "POST",
    });
    state.activeSession = res;
    await refreshPlayerBankroll();
    renderPlayView();
    showToast(`リバイ完了 (+${fmtNum(res.rebuy_info?.rebuy_amount || 0)} チップ)`);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleEndSession() {
  if (!state.activeSession) return;
  try {
    const res = await api(`/api/sessions/${state.activeSession.session_id}/end`, {
      method: "POST",
    });
    state.activeSession = null;
    await refreshPlayerBankroll();
    renderPlayView();
    const profit = res.session?.host_session_profit ?? 0;
    showToast(`セッション終了・キャッシュアウト完了（セッション収支: ${fmtSigned(profit)}）`);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function refreshPlayerBankroll() {
  const data = await api(`/api/bootstrap?player_id=${state.currentPlayerId}`);
  state.humanPlayers = data.human_players;
  renderPlayerSelector();
}

// ============================================================================
// VIEW 2: TOTAL STATS ANALYTICS
// ============================================================================
async function loadStatsView() {
  try {
    const data = await api(`/api/players/${state.currentPlayerId}/analytics`);
    renderKpiGrid(data.summary);
    renderProfitChart(data.profit_series);
    renderStyleMetrics(data.summary, data.action_breakdown);
    renderPositionStats(data.position_stats);
    renderHandRankStats(data.hand_rank_stats);
    renderRivalsTable(data.rivals);
    renderAchievements(data.achievements);
    renderTransactions(data.transactions);
  } catch (err) {
    showToast(`戦績の取得に失敗しました: ${err.message}`, true);
  }
}

function renderKpiGrid(s) {
  const profitCls = s.total_net_profit > 0 ? "pos" : s.total_net_profit < 0 ? "neg" : "";
  document.getElementById("kpiGrid").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">累計トータル収支</div>
      <div class="kpi-value ${profitCls}">${fmtSigned(s.total_net_profit)}</div>
      <div class="kpi-sub">平均 ${fmtSigned(s.avg_profit_per_hand)} / ハンド</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">勝率 / 勝利数</div>
      <div class="kpi-value gold">${s.win_rate_pct}%</div>
      <div class="kpi-sub">${fmtNum(s.hands_won)} 勝 / ${fmtNum(s.total_hands)} ハンド</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">最大勝利 / 最大損失</div>
      <div class="kpi-value pos">${fmtSigned(s.biggest_win)}</div>
      <div class="kpi-sub">最大損失 ${fmtSigned(s.biggest_loss)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">VPIP / PFR</div>
      <div class="kpi-value">${s.vpip_pct}% <span style="font-size:13px;color:var(--text-muted)">/ ${s.pfr_pct}%</span></div>
      <div class="kpi-sub">参加率 / PFレイズ率</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">最高成立役</div>
      <div class="kpi-value gold" style="font-size:17px;padding-top:4px;">${escapeHtml(s.best_hand_rank || "未記録")}</div>
      <div class="kpi-sub">WTSD ${s.wtsd_pct}% · W$SD ${s.wsd_pct}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">セッション実績</div>
      <div class="kpi-value">${fmtNum(s.total_sessions)}</div>
      <div class="kpi-sub">プラス収支セッション ${fmtNum(s.winning_sessions)} 回</div>
    </div>
  `;
}

function renderProfitChart(series) {
  const container = document.getElementById("profitChartContainer");
  if (!series || series.length === 0) {
    container.innerHTML = `<p class="empty-hint">まだ完了したハンドがありません。対戦テーブルでプレイすると推移グラフが表示されます。</p>`;
    return;
  }

  const pts = [{ seq: 0, cumulative_profit: 0, net_profit: 0, hand_number: 0, hand_rank: "開始" }, ...series];
  const W = 580;
  const H = 220;
  const pad = { top: 20, right: 18, bottom: 28, left: 52 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const vals = pts.map((p) => p.cumulative_profit);
  let minY = Math.min(0, ...vals);
  let maxY = Math.max(0, ...vals);
  if (minY === maxY) {
    minY -= 100;
    maxY += 100;
  } else {
    const span = maxY - minY;
    minY -= span * 0.12;
    maxY += span * 0.12;
  }

  const xOf = (i) => pad.left + (pts.length > 1 ? (i / (pts.length - 1)) * plotW : plotW / 2);
  const yOf = (v) => pad.top + ((maxY - v) / (maxY - minY)) * plotH;
  const zeroY = yOf(0);

  const lineCoords = pts.map((p, i) => `${xOf(i).toFixed(1)},${yOf(p.cumulative_profit).toFixed(1)}`).join(" ");
  const areaCoords =
    `${xOf(0).toFixed(1)},${zeroY.toFixed(1)} ` +
    lineCoords +
    ` ${xOf(pts.length - 1).toFixed(1)},${zeroY.toFixed(1)}`;

  const lastProfit = pts[pts.length - 1].cumulative_profit;
  const strokeColor = lastProfit >= 0 ? "#48bb78" : "#e56b70";
  const fillColor = lastProfit >= 0 ? "rgba(72, 187, 120, 0.18)" : "rgba(229, 107, 112, 0.18)";

  const circles = pts
    .slice(1)
    .map((p, idx) => {
      const cx = xOf(idx + 1).toFixed(1);
      const cy = yOf(p.cumulative_profit).toFixed(1);
      const tip = `Hand #${p.seq}: ${fmtSigned(p.net_profit)} (累計 ${fmtSigned(p.cumulative_profit)})${p.hand_rank ? " · " + p.hand_rank : ""}`;
      return `<circle cx="${cx}" cy="${cy}" r="3.5" fill="${strokeColor}" stroke="#0f1315" stroke-width="1.2"><title>${escapeHtml(tip)}</title></circle>`;
    })
    .join("");

  container.innerHTML = `
    <svg class="chart-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      <line x1="${pad.left}" y1="${zeroY.toFixed(1)}" x2="${W - pad.right}" y2="${zeroY.toFixed(1)}" stroke="rgba(235,227,210,0.22)" stroke-dasharray="4 4" />
      <text x="${pad.left - 8}" y="${(zeroY + 4).toFixed(1)}" fill="#707b82" font-size="10" text-anchor="end" font-family="JetBrains Mono">0</text>
      <text x="${pad.left - 8}" y="${pad.top + 4}" fill="#707b82" font-size="10" text-anchor="end" font-family="JetBrains Mono">${fmtSigned(Math.round(maxY))}</text>
      <text x="${pad.left - 8}" y="${H - pad.bottom}" fill="#707b82" font-size="10" text-anchor="end" font-family="JetBrains Mono">${fmtSigned(Math.round(minY))}</text>
      <polygon points="${areaCoords}" fill="${fillColor}" />
      <polyline points="${lineCoords}" fill="none" stroke="${strokeColor}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
      ${circles}
      <text x="${pad.left}" y="${H - 6}" fill="#707b82" font-size="10" font-family="JetBrains Mono">Start</text>
      <text x="${W - pad.right}" y="${H - 6}" fill="#707b82" font-size="10" text-anchor="end" font-family="JetBrains Mono">${series.length} Hands</text>
    </svg>
  `;
}

function renderStyleMetrics(summary, actionBreakdown) {
  const totalActions = actionBreakdown.reduce((acc, r) => acc + r.count, 0) || 1;
  const bars = [
    { label: "VPIP（自発的ポット参加率）", val: summary.vpip_pct, cls: "" },
    { label: "PFR（プリフロップレイズ率）", val: summary.pfr_pct, cls: "" },
    { label: "WTSD（ショーダウン到達率）", val: summary.wtsd_pct, cls: "emerald" },
    { label: "W$SD（ショーダウン勝率）", val: summary.wsd_pct, cls: "emerald" },
  ];

  const actionChips = actionBreakdown
    .map(
      (a) =>
        `<span class="col-chip">${escapeHtml(a.action_type)}: <strong>${a.count}</strong> (${Math.round((100 * a.count) / totalActions)}%)</span>`
    )
    .join("");

  document.getElementById("styleMetricsBox").innerHTML = `
    ${bars
      .map(
        (b) => `
      <div class="metric-bar-item">
        <div class="metric-bar-head">
          <span>${b.label}</span>
          <span class="mono">${b.val}%</span>
        </div>
        <div class="metric-track">
          <div class="metric-fill ${b.cls}" style="width:${Math.min(100, b.val)}%"></div>
        </div>
      </div>
    `
      )
      .join("")}
    <div style="margin-top:6px;">
      <div style="font-size:11px; color:var(--text-muted); margin-bottom:6px;">アクション選択内訳 (hand_actions)</div>
      <div class="schema-columns-wrap" style="margin-bottom:0;">${actionChips || '<span class="empty-hint">記録なし</span>'}</div>
    </div>
  `;
}

function renderPositionStats(rows) {
  const tbody = document.querySelector("#positionStatsTable tbody");
  tbody.innerHTML = rows
    .map((r) => {
      const cls = r.total_net_profit > 0 ? "val-pos" : r.total_net_profit < 0 ? "val-neg" : "";
      return `
        <tr>
          <td><span class="pos-tag">${escapeHtml(r.position_code)}</span> ${escapeHtml(r.position_name_ja)}</td>
          <td class="num">${fmtNum(r.hands_played)}</td>
          <td class="num">${r.win_rate_pct}%</td>
          <td class="num">${r.vpip_pct}%</td>
          <td class="num">${r.pfr_pct}%</td>
          <td class="num ${cls}">${fmtSigned(r.total_net_profit)}</td>
        </tr>
      `;
    })
    .join("");
}

function renderHandRankStats(rows) {
  const maxOcc = Math.max(1, ...rows.map((r) => r.occurrences));
  document.getElementById("handRankBars").innerHTML = rows
    .map((r) => {
      const pct = Math.round((100 * r.occurrences) / maxOcc);
      const cls = r.total_net_profit > 0 ? "val-pos" : r.total_net_profit < 0 ? "val-neg" : "";
      return `
        <div class="rank-bar-row">
          <span class="rank-bar-name">${escapeHtml(r.rank_name_ja)}</span>
          <div class="rank-bar-track"><div class="rank-bar-fill" style="width:${pct}%"></div></div>
          <span class="mono" style="text-align:right;">${r.occurrences}回 (${r.win_rate_pct}%)</span>
          <span class="mono ${cls}" style="text-align:right;">${fmtSigned(r.total_net_profit)}</span>
        </div>
      `;
    })
    .join("");
}

function renderRivalsTable(rows) {
  const tbody = document.querySelector("#rivalsTable tbody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-hint">対戦記録がありません</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map((r) => {
      const cls = r.my_net_in_shared_hands > 0 ? "val-pos" : r.my_net_in_shared_hands < 0 ? "val-neg" : "";
      return `
        <tr>
          <td><strong>${escapeHtml(r.opponent_name)}</strong></td>
          <td><span class="ai-style-badge">${escapeHtml(r.style_name || "-")}</span></td>
          <td class="num">${fmtNum(r.shared_hands)}</td>
          <td class="num">${r.my_wins} / ${r.opp_wins}</td>
          <td class="num ${cls}">${fmtSigned(r.my_net_in_shared_hands)}</td>
        </tr>
      `;
    })
    .join("");
}

function renderAchievements(list) {
  document.getElementById("achievementsGrid").innerHTML = list
    .map(
      (a) => `
      <div class="ach-card ${a.unlocked ? "unlocked" : "locked"}">
        <div class="ach-title">
          <span>${escapeHtml(a.title)}</span>
          <span class="ach-badge ${a.unlocked ? "ok" : "no"}">${a.unlocked ? "達成" : "未達成"}</span>
        </div>
        <div class="ach-desc">${escapeHtml(a.description)}</div>
      </div>
    `
    )
    .join("");
}

function renderTransactions(list) {
  const tbody = document.querySelector("#transactionsTable tbody");
  if (!list.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-hint">取引履歴なし</td></tr>`;
    return;
  }
  tbody.innerHTML = list
    .map((tx) => {
      const cls = tx.amount > 0 ? "val-pos" : tx.amount < 0 ? "val-neg" : "";
      return `
        <tr>
          <td class="mono">#${tx.transaction_id}</td>
          <td><span class="col-chip">${escapeHtml(tx.tx_type)}</span></td>
          <td class="num ${cls}">${fmtSigned(tx.amount)}</td>
          <td class="num">${fmtNum(tx.balance_after)}</td>
          <td>${escapeHtml(tx.note || "-")}</td>
          <td class="mono" style="color:var(--text-muted);">${escapeHtml(tx.created_at)}</td>
        </tr>
      `;
    })
    .join("");
}

// ============================================================================
// VIEW 3: HAND HISTORY & REPLAY
// ============================================================================
async function loadHistoryView() {
  try {
    const sessRes = await api(`/api/players/${state.currentPlayerId}/sessions`);
    renderSessionList(sessRes.sessions);
    await loadHandsHistoryList(state.selectedHistorySessionId);
  } catch (err) {
    showToast(`履歴取得エラー: ${err.message}`, true);
  }
}

function renderSessionList(sessions) {
  const container = document.getElementById("sessionList");
  const allActive = state.selectedHistorySessionId === null ? "active" : "";
  let html = `
    <div class="session-item ${allActive}" data-session-id="">
      <div style="font-weight:600;">すべてのセッション</div>
      <div style="font-size:11px; color:var(--text-muted);">累計 ${sessions.length} セッション</div>
    </div>
  `;
  html += sessions
    .map((s) => {
      const active = state.selectedHistorySessionId === s.session_id ? "active" : "";
      const cls = s.host_session_profit > 0 ? "val-pos" : s.host_session_profit < 0 ? "val-neg" : "";
      return `
        <div class="session-item ${active}" data-session-id="${s.session_id}">
          <div style="display:flex; justify-content:space-between; font-weight:600; font-size:12.5px;">
            <span>Session #${s.session_id}</span>
            <span class="mono ${cls}">${fmtSigned(s.host_session_profit)}</span>
          </div>
          <div style="font-size:11px; color:var(--text-secondary); margin-top:2px;">${escapeHtml(s.variant_name)}</div>
          <div style="font-size:11px; color:var(--text-muted); margin-top:2px;">${s.hands_played} hands · ${escapeHtml(s.started_at)}</div>
        </div>
      `;
    })
    .join("");

  container.innerHTML = html;
  container.querySelectorAll(".session-item").forEach((el) => {
    el.addEventListener("click", () => {
      const sid = el.dataset.sessionId;
      state.selectedHistorySessionId = sid ? Number(sid) : null;
      renderSessionList(sessions);
      loadHandsHistoryList(state.selectedHistorySessionId);
    });
  });
}

async function loadHandsHistoryList(sessionId) {
  const q = sessionId ? `?session_id=${sessionId}&limit=80` : "?limit=80";
  const res = await api(`/api/players/${state.currentPlayerId}/hands${q}`);
  document.getElementById("handsListTitle").textContent = sessionId
    ? `Session #${sessionId} のハンド履歴 (${res.hands.length}件)`
    : `全ハンド履歴 (${res.hands.length}件)`;

  const container = document.getElementById("handsHistoryList");
  if (!res.hands.length) {
    container.innerHTML = `<p class="empty-hint">ハンド履歴がありません。</p>`;
    return;
  }

  container.innerHTML = res.hands
    .map((h) => {
      const active = state.selectedHistoryHandId === h.hand_id ? "active" : "";
      const cls = h.net_profit > 0 ? "val-pos" : h.net_profit < 0 ? "val-neg" : "";
      const c1 = renderCardHtml(parseCodeToCard(h.hole_card_1_code), "xs");
      const c2 = renderCardHtml(parseCodeToCard(h.hole_card_2_code), "xs");
      const boardHtml = h.board_cards
        ? h.board_cards
            .split(" ")
            .map((code) => renderCardHtml(parseCodeToCard(code), "xs"))
            .join("")
        : `<span style="font-size:11px; color:var(--text-muted);">プリフロップ決着</span>`;

      return `
        <div class="hand-item ${active}" data-hand-id="${h.hand_id}">
          <div class="hand-item-top">
            <div>
              <span class="mono" style="font-weight:600;">Hand #${h.hand_id}</span>
              <span class="pos-tag">${escapeHtml(h.position_code)}</span>
              <span style="font-size:11px; color:var(--text-muted);">${escapeHtml(h.final_hand_rank || (h.folded_street ? h.folded_street + " フォールド" : h.final_street))}</span>
            </div>
            <span class="mono ${cls}">${fmtSigned(h.net_profit)}</span>
          </div>
          <div class="hand-item-cards">
            <div class="mini-cards-group">${c1}${c2}</div>
            <span style="color:var(--text-muted); font-size:11px;">|</span>
            <div class="mini-cards-group">${boardHtml}</div>
            <span class="mono" style="margin-left:auto; font-size:11px; color:var(--gold);">Pot ${fmtNum(h.pot_total)}</span>
          </div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll(".hand-item").forEach((el) => {
    el.addEventListener("click", () => {
      const hid = Number(el.dataset.handId);
      state.selectedHistoryHandId = hid;
      container.querySelectorAll(".hand-item").forEach((x) => x.classList.toggle("active", Number(x.dataset.handId) === hid));
      loadHandDetail(hid);
    });
  });

  if (!state.selectedHistoryHandId && res.hands.length > 0) {
    state.selectedHistoryHandId = res.hands[0].hand_id;
    container.firstElementChild?.classList.add("active");
    loadHandDetail(res.hands[0].hand_id);
  }
}

async function loadHandDetail(handId) {
  const detail = await api(`/api/hands/${handId}`);
  const box = document.getElementById("handDetailBox");
  const h = detail.hand;

  const boardHtml = detail.community_cards.length
    ? detail.community_cards.map((c) => renderCardHtml(c, "sm")).join("")
    : `<span style="font-size:12px; color:var(--text-secondary);">コミュニティカードなし（プリフロップ終了）</span>`;

  const playersRows = detail.players
    .map((p) => {
      const cls = p.net_profit > 0 ? "val-pos" : p.net_profit < 0 ? "val-neg" : "";
      return `
        <tr>
          <td>
            <span class="pos-tag">${escapeHtml(p.position_code)}</span>
            <strong>${escapeHtml(p.display_name)}</strong>
          </td>
          <td class="mono">${escapeHtml(p.card1_label)} ${escapeHtml(p.card2_label)}</td>
          <td>${escapeHtml(p.best_hand_label || (p.folded_street ? `${p.folded_street} フォールド` : "-"))}</td>
          <td class="num ${cls}">${fmtSigned(p.net_profit)}</td>
        </tr>
      `;
    })
    .join("");

  let actionsHtml = "";
  let lastSt = "";
  for (const a of detail.actions) {
    if (a.street !== lastSt) {
      lastSt = a.street;
      actionsHtml += `<div class="log-street-sep">${escapeHtml(a.street)}</div>`;
    }
    actionsHtml += `
      <div class="log-row">
        <span class="log-actor">${escapeHtml(a.display_name)}</span>
        <span class="log-act">${escapeHtml(actionLabelJa(a.action_type, a.amount))} <span style="color:var(--text-muted)">(Pot ${fmtNum(a.pot_after)})</span></span>
      </div>
    `;
  }

  box.innerHTML = `
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
      <div>
        <strong class="mono">Hand #${h.hand_id}</strong> (Session #${h.session_id} · #${h.hand_number})
        <div style="font-size:11.5px; color:var(--text-muted);">${escapeHtml(h.variant_name)} · ${escapeHtml(h.ended_at || h.started_at)}</div>
      </div>
      <span class="db-counter-pill">POT ${fmtNum(h.pot_total)}</span>
    </div>

    <div class="detail-board-row">
      <span style="font-size:11px; color:var(--gold); font-weight:600; margin-right:6px;">BOARD</span>
      ${boardHtml}
    </div>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>プレイヤー</th>
            <th>ホールカード</th>
            <th>最終役 / 結果</th>
            <th class="num">収支</th>
          </tr>
        </thead>
        <tbody>${playersRows}</tbody>
      </table>
    </div>

    <div>
      <div style="font-size:12px; font-weight:600; margin-bottom:6px;">ストリート別アクション履歴 (${detail.actions.length}件)</div>
      <div style="max-height:240px; overflow-y:auto;">${actionsHtml}</div>
    </div>
  `;
}

// ============================================================================
// VIEW 4: DATABASE SCHEMA & SQL EXPLORER
// ============================================================================
async function loadDbView() {
  try {
    const schema = await api("/api/db/schema");
    state.dbSchema = schema;

    document.getElementById("dbCounters").innerHTML = `
      <span class="db-counter-pill">テーブル ${schema.table_count}</span>
      <span class="db-counter-pill">ビュー ${schema.view_count}</span>
      <span class="db-counter-pill">トリガー ${schema.trigger_count}</span>
      <span class="db-counter-pill">インデックス ${schema.index_count}</span>
    `;

    const tList = document.getElementById("dbTableList");
    tList.innerHTML = schema.tables
      .map(
        (t) => `
        <button class="db-obj-btn ${state.selectedDbObject === t.name ? "active" : ""}" data-obj="${escapeHtml(t.name)}">
          <span>${escapeHtml(t.name)}</span>
          <span style="color:var(--text-muted)">${fmtNum(t.row_count)}</span>
        </button>
      `
      )
      .join("");

    const vList = document.getElementById("dbViewList");
    vList.innerHTML = schema.views
      .map(
        (v) => `
        <button class="db-obj-btn ${state.selectedDbObject === v.name ? "active" : ""}" data-obj="${escapeHtml(v.name)}">
          <span>${escapeHtml(v.name)}</span>
          <span style="color:var(--text-muted)">VIEW</span>
        </button>
      `
      )
      .join("");

    document.querySelectorAll(".db-obj-btn").forEach((btn) => {
      btn.addEventListener("click", () => selectDbObject(btn.dataset.obj));
    });

    // Render preset SQL buttons once
    const presetBox = document.getElementById("presetSqlBtns");
    presetBox.innerHTML = PRESET_QUERIES.map(
      (q, i) => `<button class="btn-chip" data-preset="${i}">${escapeHtml(q.label)}</button>`
    ).join("");
    presetBox.querySelectorAll(".btn-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = PRESET_QUERIES[Number(btn.dataset.preset)];
        document.getElementById("sqlEditor").value = q.sql;
        runCustomSql();
      });
    });

    if (!state.selectedDbObject && schema.tables.length > 0) {
      await selectDbObject("hand_players");
    } else if (state.selectedDbObject) {
      await selectDbObject(state.selectedDbObject);
    }

    await runCustomSql();
  } catch (err) {
    showToast(`DBスキーマ取得エラー: ${err.message}`, true);
  }
}

async function selectDbObject(name) {
  state.selectedDbObject = name;
  document.querySelectorAll(".db-obj-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.obj === name);
  });

  const tableMeta = state.dbSchema?.tables.find((t) => t.name === name);
  const schemaWrap = document.getElementById("selectedTableSchema");
  document.getElementById("selectedDbObjectTitle").textContent = tableMeta
    ? `テーブル: ${name}`
    : `ビュー: ${name}`;

  if (tableMeta) {
    const fkCols = new Map(tableMeta.foreign_keys.map((fk) => [fk.from, `${fk.table}.${fk.to}`]));
    schemaWrap.innerHTML = tableMeta.columns
      .map((c) => {
        const isPk = c.pk > 0;
        const fkTarget = fkCols.get(c.name);
        const cls = isPk ? "col-chip pk" : fkTarget ? "col-chip fk" : "col-chip";
        const suffix = isPk ? " PK" : fkTarget ? ` → ${fkTarget}` : "";
        return `<span class="${cls}">${escapeHtml(c.name)} <span style="opacity:0.7">${escapeHtml(c.type || "")}${escapeHtml(suffix)}</span></span>`;
      })
      .join("");
  } else {
    schemaWrap.innerHTML = `<span class="col-chip pk">SQL VIEW（複数テーブルのJOIN・集計定義）</span>`;
  }

  const data = await api(`/api/db/table/${encodeURIComponent(name)}?limit=40`);
  document.getElementById("selectedDbObjectCount").textContent =
    `${fmtNum(data.total_rows)} 行（最大40件表示）`;
  document.getElementById("selectedTableData").innerHTML = renderResultTable(data.columns, data.rows);
}

async function runCustomSql() {
  const sql = document.getElementById("sqlEditor").value;
  const out = document.getElementById("sqlResultBox");
  try {
    const res = await api("/api/db/query", {
      method: "POST",
      body: JSON.stringify({ sql }),
    });
    out.innerHTML =
      `<div style="font-size:11px; color:var(--text-muted); margin-bottom:6px;">結果: ${res.row_count} 行${res.truncated ? "（上限200行で切り詰め）" : ""}</div>` +
      renderResultTable(res.columns, res.rows);
  } catch (err) {
    out.innerHTML = `<div style="color:#feb2b2; font-size:12.5px; padding:8px;">SQLエラー: ${escapeHtml(err.message)}</div>`;
  }
}

function renderResultTable(columns, rows) {
  if (!columns || columns.length === 0) {
    return `<p class="empty-hint">結果セットが空です。</p>`;
  }
  const head = columns.map((c) => `<th class="mono">${escapeHtml(c)}</th>`).join("");
  const body = rows
    .map(
      (row) =>
        `<tr>${row.map((val) => `<td class="mono">${val === null ? '<span style="color:var(--text-muted)">NULL</span>' : escapeHtml(val)}</td>`).join("")}</tr>`
    )
    .join("");
  return `<table class="data-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

// ============================================================================
// Event Bindings
// ============================================================================
document.addEventListener("DOMContentLoaded", () => {
  // Navigation tabs
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Player switch
  document.getElementById("playerSelect").addEventListener("change", async (e) => {
    state.currentPlayerId = Number(e.target.value);
    state.selectedHistorySessionId = null;
    state.selectedHistoryHandId = null;
    await bootstrap();
    if (state.activeTab === "stats") loadStatsView();
    if (state.activeTab === "history") loadHistoryView();
  });

  // New player modal
  const modal = document.getElementById("newPlayerModal");
  const closeModal = () => modal.classList.add("hidden");
  document.getElementById("btnOpenNewPlayer").addEventListener("click", () => {
    modal.classList.remove("hidden");
    document.getElementById("newPlayerName").focus();
  });
  document.getElementById("btnCloseNewPlayer").addEventListener("click", closeModal);
  document.getElementById("btnCancelNewPlayer").addEventListener("click", closeModal);
  document.getElementById("newPlayerForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const name = document.getElementById("newPlayerName").value;
      const bankroll = Number(document.getElementById("newPlayerBankroll").value);
      const res = await api("/api/players", {
        method: "POST",
        body: JSON.stringify({ display_name: name, initial_bankroll: bankroll }),
      });
      state.currentPlayerId = res.player.player_id;
      document.getElementById("newPlayerName").value = "";
      closeModal();
      showToast(`プレイヤー「${res.player.display_name}」を作成しました`);
      await bootstrap();
      if (state.activeTab === "stats") loadStatsView();
      if (state.activeTab === "history") loadHistoryView();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Lobby controls
  document.getElementById("aiCountSlider").addEventListener("input", (e) => {
    state.aiCount = Number(e.target.value);
    renderAiRosterPreview();
  });
  document.getElementById("btnStartSession").addEventListener("click", handleStartSession);

  // Table action controls
  document.getElementById("btnFold").addEventListener("click", () => handleHumanAction("FOLD"));
  document.getElementById("btnCheckCall").addEventListener("click", (e) => {
    handleHumanAction(e.currentTarget.dataset.action || "CHECK");
  });

  const slider = document.getElementById("raiseSlider");
  const input = document.getElementById("raiseInput");
  slider.addEventListener("input", () => {
    input.value = slider.value;
  });
  input.addEventListener("input", () => {
    slider.value = input.value;
  });

  document.querySelectorAll(".quick-bets .btn-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const legal = state.activeSession?.legal_actions;
      if (!legal) return;
      const mult = btn.dataset.mult;
      let val = legal.min_raise_to;
      if (mult === "half") val = Math.max(legal.min_raise_to, Math.round(legal.pot * 0.5));
      if (mult === "pot") val = Math.max(legal.min_raise_to, legal.pot);
      if (mult === "allin") val = legal.max_raise_to;
      val = Math.max(legal.min_raise_to, Math.min(legal.max_raise_to, val));
      slider.value = val;
      input.value = val;
    });
  });

  document.getElementById("btnRaise").addEventListener("click", (e) => {
    const action = e.currentTarget.dataset.action || "RAISE";
    const val = Number(input.value);
    const legal = state.activeSession?.legal_actions;
    if (legal && val >= legal.max_raise_to) {
      handleHumanAction("ALL_IN", val);
    } else {
      handleHumanAction(action, val);
    }
  });

  document.getElementById("btnNextHand").addEventListener("click", handleNextHand);
  document.getElementById("btnRebuy").addEventListener("click", handleRebuy);
  document.getElementById("btnEndSession").addEventListener("click", handleEndSession);
  document.getElementById("btnViewStatsAfterHand").addEventListener("click", () => switchTab("stats"));
  document.getElementById("btnRefreshStats").addEventListener("click", loadStatsView);
  document.getElementById("btnRunSql").addEventListener("click", runCustomSql);

  bootstrap();
});

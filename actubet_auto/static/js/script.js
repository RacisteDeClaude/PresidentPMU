let currentView = "all";
let usersCache = [];

async function chargerUtilisateurs(selectId = null) {
    const res = await fetch("/api/utilisateurs");
    usersCache = await res.json();
    const select = document.getElementById("active-user");
    const prev = selectId || select.value;

    select.innerHTML = "";
    usersCache.forEach(u => {
        const opt = document.createElement("option");
        opt.value = u.id;
        opt.textContent = `${u.pseudo} (${u.solde} pts)`;
        select.appendChild(opt);
    });

    if (prev) select.value = prev;
    majBadgeSolde();
}

function majBadgeSolde() {
    const id = parseInt(document.getElementById("active-user").value);
    const u = usersCache.find(item => item.id === id);
    if (u) {
        document.getElementById("user-balance").textContent = `🪙 ${u.solde} pts`;
    }
}

async function ajouterUtilisateur() {
    const pseudo = prompt("Pseudo du nouveau parieur :");
    if (!pseudo || !pseudo.trim()) return;

    const res = await fetch("/api/utilisateurs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pseudo: pseudo.trim() })
    });
    if (!res.ok) {
        const err = await res.json();
        alert(err.error || "Erreur");
        return;
    }
    const created = await res.json();
    await chargerUtilisateurs(created.id);
    chargerEvenements();
}

function afficherNotificationAuto(resolutions) {
    if (!resolutions || resolutions.length === 0) return;
    const toast = document.getElementById("oracle-toast");
    toast.innerHTML = resolutions.map(r =>
        `<div>🤖 <strong>Classement automatique (${r.resultat}) :</strong> ${r.titre} — <em>${r.preuve}</em></div>`
    ).join("");
    toast.classList.remove("hidden");
}

async function verifierOracle() {
    const res = await fetch("/api/oracle/verifier", { method: "POST" });
    const data = await res.json();
    if (data.resolutions && data.resolutions.length > 0) {
        afficherNotificationAuto(data.resolutions);
    } else {
        alert("Vérification terminée : aucun nouvel événement n'a encore atteint sa condition ou sa date limite.");
    }
    await chargerUtilisateurs();
    await chargerEvenements();
    await chargerParis();
}

async function chargerActualitesLive() {
    const container = document.getElementById("live-news-list");
    container.innerHTML = "<span class='deadline'>Lecture des dépêches en cours...</span>";
    const res = await fetch("/api/actualites-live");
    const news = await res.json();

    container.innerHTML = "";
    news.forEach(item => {
        const chip = document.createElement("div");
        chip.className = "news-chip";
        const safeTitle = item.titre.replace(/"/g, "&quot;");
        chip.innerHTML = `
            <div>${item.titre}</div>
            <div class="news-chip-actions">
                <a href="${item.lien}" target="_blank" rel="noopener">Source ↗</a>
                <button type="button" class="btn btn-secondary btn-sm" onclick="preparerPariDepuisActu('${safeTitle.replace(/'/g, "\'")}')">+ Parier dessus</button>
            </div>
        `;
        container.appendChild(chip);
    });
}

function preparerPariDepuisActu(titreActu) {
    const details = document.getElementById("create-details");
    details.open = true;
    document.getElementById("titre").value = `L'actualité « ${titreActu} » va-t-elle avoir une suite officielle ?`;
    const mots = titreActu.split(" ").filter(w => w.length > 5).slice(0, 3).join(",");
    document.getElementById("regle_oracle").value = mots.toLowerCase();
}

function majPlaceholderRegle() {
    const type = document.getElementById("type_oracle").value;
    const input = document.getElementById("regle_oracle");
    if (type === "MOTS_CLES_RSS") {
        input.placeholder = "Mots-clés RSS séparés par virgule (ex: inflation,bce,taux)";
    } else if (type === "CRYPTO_EUR") {
        input.placeholder = "Condition prix (ex: bitcoin>85000 ou bitcoin<75000)";
    } else if (type === "METEO_PARIS") {
        input.placeholder = "Condition météo (ex: temp>15 ou temp<5)";
    }
}

function basculerVue(vue) {
    currentView = vue;
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
    document.getElementById(`btn-${vue}`).classList.add("active");

    const filtersPanel = document.getElementById("filters-panel");
    const title = document.getElementById("view-title");

    if (vue === "top5") {
        filtersPanel.style.display = "none";
        title.textContent = "🔥 Top 5 des événements les plus pariés";
    } else if (vue === "mine") {
        filtersPanel.style.display = "grid";
        title.textContent = "✍️ Mes événements créés";
    } else {
        filtersPanel.style.display = "grid";
        title.textContent = "🌍 Événements d'actualité surveillés";
    }
    chargerEvenements();
}

async function chargerEvenements() {
    const userId = document.getElementById("active-user").value;
    let url = "/api/evenements";

    if (currentView === "top5") {
        url = "/api/evenements/top5";
    } else {
        const params = new URLSearchParams();
        const q = document.getElementById("search-q").value;
        const cat = document.getElementById("filter-categorie").value;
        const statut = document.getElementById("filter-statut").value;

        if (q) params.append("q", q);
        if (cat) params.append("categorie", cat);
        if (statut) params.append("statut", statut);
        if (currentView === "mine" && userId) params.append("createur_id", userId);

        url = `/api/evenements?${params.toString()}`;
    }

    const res = await fetch(url);
    const data = await res.json();

    if (data.auto_resolutions && data.auto_resolutions.length > 0) {
        afficherNotificationAuto(data.auto_resolutions);
        await chargerUtilisateurs();
        await chargerParis();
    }

    afficherEvenements(data.evenements || []);
}

function afficherEvenements(events) {
    const grid = document.getElementById("catalogue");
    document.getElementById("events-count").textContent = `${events.length} événement${events.length > 1 ? "s" : ""}`;
    grid.innerHTML = "";

    if (events.length === 0) {
        grid.innerHTML = "<p class='deadline'>Aucun événement trouvé.</p>";
        return;
    }

    events.forEach((ev, idx) => {
        const totalVol = (ev.volume_vrai || 0) + (ev.volume_faux || 0);
        const pctVrai = totalVol > 0 ? Math.round((ev.volume_vrai / totalVol) * 100) : 50;
        const pctFaux = 100 - pctVrai;
        const rank = currentView === "top5" ? `#${idx + 1} — ` : "";

        const card = document.createElement("article");
        card.className = `market-card ${ev.statut === "RESOLU" ? "resolu-" + ev.resultat : ""}`;

        const betZoneHtml = ev.statut === "OUVERT"
            ? `
                <div class="bet-box">
                    <div class="bet-amount-row">
                        <span>Mise (crédits) :</span>
                        <input type="number" id="mise-${ev.id}" value="100" min="10" step="10">
                    </div>
                    <div class="bet-buttons">
                        <button class="btn btn-vrai" onclick="parier(${ev.id}, 'VRAI')">VRAI • x${Number(ev.cote_vrai).toFixed(2)}</button>
                        <button class="btn btn-faux" onclick="parier(${ev.id}, 'FAUX')">FAUX • x${Number(ev.cote_faux).toFixed(2)}</button>
                    </div>
                </div>
            `
            : `
                <div class="resolved-banner">
                    <div class="resolved-status" style="color: ${ev.resultat === 'VRAI' ? '#34d399' : '#fb7185'}">
                        ${ev.resultat === 'VRAI' ? '✅ CLASSÉ VRAI (Réalisé)' : '❌ CLASSÉ FAUX (Non réalisé)'}
                    </div>
                    <div class="resolved-proof">${ev.preuve_auto || ""}</div>
                </div>
            `;

        card.innerHTML = `
            <div class="market-top">
                <span class="cat-badge">${ev.categorie}</span>
                <span class="deadline">Limite : ${ev.date_cloture}</span>
            </div>
            <div class="market-title">${rank}${ev.titre}</div>
            ${ev.description ? `<div class="market-desc">${ev.description}</div>` : ""}
            <div class="oracle-rule-tag">
                🤖 <strong>Règle auto (${ev.type_oracle}) :</strong> <code>${ev.regle_oracle}</code>
            </div>
            <div class="prob-bar-wrap">
                <div class="prob-labels">
                    <span style="color:#34d399">VRAI ${pctVrai}% (${ev.volume_vrai} pts)</span>
                    <span style="color:#fb7185">${pctFaux}% (${ev.volume_faux} pts) FAUX</span>
                </div>
                <div class="prob-bar">
                    <div class="prob-fill" style="width: ${pctVrai}%"></div>
                </div>
            </div>
            ${betZoneHtml}
            <div class="market-footer">
                <span>Par <strong>${ev.createur}</strong> • ${ev.source_info}</span>
                <button class="btn btn-danger btn-sm" onclick="supprimerEvenement(${ev.id})">Supprimer</button>
            </div>
        `;
        grid.appendChild(card);
    });
}

function reinitialiserFiltres() {
    document.getElementById("search-q").value = "";
    document.getElementById("filter-categorie").value = "";
    document.getElementById("filter-statut").value = "";
    chargerEvenements();
}

document.getElementById("form-ajout").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
        titre: document.getElementById("titre").value,
        categorie: document.getElementById("categorie").value,
        date_cloture: document.getElementById("date_cloture").value,
        type_oracle: document.getElementById("type_oracle").value,
        regle_oracle: document.getElementById("regle_oracle").value,
        cote_vrai: document.getElementById("cote_vrai").value,
        cote_faux: document.getElementById("cote_faux").value,
        description: document.getElementById("description").value,
        createur_id: document.getElementById("active-user").value
    };

    const res = await fetch("/api/evenements", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });

    if (res.ok) {
        e.target.reset();
        const nextWeek = new Date(Date.now() + 7 * 86400000).toISOString().split("T")[0];
        document.getElementById("date_cloture").value = nextWeek;
        await chargerUtilisateurs();
        await chargerEvenements();
        await chargerParis();
    } else {
        const err = await res.json();
        alert(err.error || "Erreur lors de la création.");
    }
});

async function parier(eventId, choix) {
    const userId = document.getElementById("active-user").value;
    const mise = parseInt(document.getElementById(`mise-${eventId}`).value);

    const res = await fetch("/api/paris", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            evenement_id: eventId,
            utilisateur_id: userId,
            choix: choix,
            mise: mise
        })
    });

    const data = await res.json();
    if (!res.ok) {
        alert(data.error || "Impossible de parier");
        return;
    }

    await chargerUtilisateurs();
    await chargerEvenements();
    await chargerParis();
}

async function supprimerEvenement(id) {
    if (!confirm("Supprimer cet événement ?")) return;
    await fetch(`/api/evenements/${id}`, { method: "DELETE" });
    chargerEvenements();
    chargerParis();
}

async function chargerParis() {
    const res = await fetch("/api/paris");
    const paris = await res.json();
    const list = document.getElementById("bets-list");

    if (paris.length === 0) {
        list.innerHTML = "<p class='deadline'>Aucun pari placé pour le moment.</p>";
        return;
    }

    list.innerHTML = paris.map(p => {
        const statusBadge = p.statut === "GAGNE"
            ? `<span style="color:#34d399; font-weight:700">✅ Gagné (+${p.gain} pts)</span>`
            : p.statut === "PERDU"
                ? `<span style="color:#fb7185">❌ Perdu</span>`
                : `<span style="color:#f59e0b">⏳ En attente</span>`;

        return `
            <div class="bet-row">
                <div><strong>${p.parieur}</strong> a misé <strong>${p.mise} pts</strong> sur <strong>${p.choix}</strong> (cote x${Number(p.cote_prise).toFixed(2)}) — <em>${p.evenement_titre}</em></div>
                <div>${statusBadge}</div>
            </div>
        `;
    }).join("");
}

document.getElementById("active-user").addEventListener("change", () => {
    majBadgeSolde();
    if (currentView === "mine") chargerEvenements();
});

// Vérification automatique toutes les 60 secondes
setInterval(() => {
    chargerEvenements();
}, 60000);

(async function init() {
    const nextWeek = new Date(Date.now() + 7 * 86400000).toISOString().split("T")[0];
    document.getElementById("date_cloture").value = nextWeek;

    await chargerUtilisateurs();
    await chargerActualitesLive();
    await chargerEvenements();
    await chargerParis();
})();

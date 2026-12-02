/* Compressor de PDF — lógica da interface. Fala com o Python via window.pywebview.api. */
(() => {
  "use strict";

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const mb = (b) => (b / 1e6).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " MB";
  const pct = (a, b) => (a ? Math.round(100 * (1 - b / a)) : 0);

  const ICONE_PDF = '<svg viewBox="0 0 24 24"><path d="M14 3v4a1 1 0 0 0 1 1h4"/><path d="M17 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7l5 5v11a2 2 0 0 1-2 2Z"/></svg>';
  const ICONE_X = '<svg viewBox="0 0 24 24"><path d="M18 6 6 18M6 6l12 12"/></svg>';
  const ICONE_OK = '<svg viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5"/></svg>';
  const ICONE_ALERTA = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>';
  const ICONE_OLHO = '<svg viewBox="0 0 24 24"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
  const ICONE_PASTA = '<svg viewBox="0 0 24 24"><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>';
  const ICONE_TESOURA = '<svg viewBox="0 0 24 24"><circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.12 15.88M14.47 14.48 20 20M8.12 8.12 12 12"/></svg>';

  const estado = {
    api: null,
    opcoes: {},
    presets: {},
    niveis: [],
    itens: [],
    rodando: false,
    etapa: {}, // id -> {texto, progresso, indice}
    visor: null,
  };

  // ------------------------------------------------------------------ tema
  const consultaEscuro = window.matchMedia("(prefers-color-scheme: dark)");
  function aplicarTema() {
    const t = estado.opcoes.tema || "sistema";
    const escuro = t === "escuro" || (t === "sistema" && consultaEscuro.matches);
    document.documentElement.dataset.theme = escuro ? "dark" : "light";
    $$(".tema button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.tema === t)));
  }
  consultaEscuro.addEventListener?.("change", aplicarTema);

  // Tamanho do texto: amplia a interface inteira (como o zoom do navegador), mantendo as proporções.
  function fatorTexto() { return (Number(estado.opcoes.tamanho_texto) || 100) / 100; }
  function aplicarTexto() {
    const f = fatorTexto();
    if (document.documentElement.style.zoom !== String(f)) {
      document.documentElement.style.zoom = String(f);
      if (visor.item) visor.render();
    }
    $$(".texto button").forEach((b) => b.setAttribute("aria-checked", String(Number(b.dataset.texto) === Math.round(f * 100))));
  }

  // ------------------------------------------------------------------ opções
  async function salvar(parcial) {
    estado.opcoes = await estado.api.salvar_opcoes(parcial);
    renderOpcoes();
  }

  function renderOpcoes() {
    const o = estado.opcoes;
    $$(".switch").forEach((s) => s.setAttribute("aria-checked", String(!!o[s.dataset.opcao])));
    const preset = Object.entries(estado.presets).find(([, m]) => m === o.modelo_nome);
    const sel = $("#preset");
    if (document.activeElement !== $("#modelo")) $("#modelo").value = o.modelo_nome || "";
    sel.value = preset ? preset[0] : "__personalizado";
    $$("[data-destino]").forEach((b) =>
      b.setAttribute("aria-checked", String((b.dataset.destino === "outra") === !!o.usar_pasta_destino)));
    $("#destino-outra").hidden = !o.usar_pasta_destino;
    $("#destino-caminho").textContent = o.pasta_destino || "Nenhuma pasta escolhida";
    $("#destino-caminho").title = o.pasta_destino || "";
    aplicarTema();
    aplicarTexto();
    atualizarPreviaNome($("#modelo").value);
  }

  let previaTimer;
  function atualizarPreviaNome(modelo) {
    clearTimeout(previaTimer);
    previaTimer = setTimeout(async () => {
      const r = await estado.api.previa_nome(modelo);
      const el = $("#previa-nome");
      el.classList.toggle("erro", !r.ok);
      $("#modelo").classList.toggle("invalida", !r.ok);
      el.textContent = r.ok ? "Exemplo: " + r.exemplo : r.erro;
    }, 120);
  }

  function montarEtapas() {
    const ol = $("#etapas");
    const linhas = estado.niveis.map((n, i) => {
      const det = n.dpi ? `<span class="badge mono">${n.dpi} DPI · q${n.qualidade}</span>` : `<span class="badge">sem perda</span>`;
      const nome = n.dpi ? `Nível ${n.nome}` : "Otimização sem perda";
      return `<li data-i="${i}"><span class="num">${i + 1}</span><span class="nome">${esc(nome)}</span>${det}</li>`;
    });
    linhas.push(`<li class="dividir" data-i="${estado.niveis.length}"><span class="num">${ICONE_TESOURA}</span><span class="nome">Se ainda não couber: dividir em partes iguais</span><span class="badge">≤ limite</span></li>`);
    ol.innerHTML = linhas.join("");
  }

  function destacarEtapa(indice) {
    $$("#etapas li").forEach((li) => {
      const i = Number(li.dataset.i);
      li.classList.toggle("ativa", indice !== null && i === indice);
      li.classList.toggle("feita", indice !== null && i < indice);
    });
  }

  // ------------------------------------------------------------------ lista
  function badgeDe(item) {
    const r = item.resultado || {};
    switch (item.situacao) {
      case "fila": return `<span class="badge">Na fila</span>`;
      case "processando": return `<span class="badge info"><span class="spinner"></span>Processando</span>`;
      case "erro": return `<span class="badge erro">${ICONE_ALERTA}Erro</span>`;
      case "concluido":
        if (r.situacao === "intacto") return `<span class="badge">${ICONE_OK}Já cabia</span>`;
        if (r.situacao === "dividido") return `<span class="badge aviso">${ICONE_TESOURA}${r.arquivos.length} partes</span>`;
        return `<span class="badge sucesso">${ICONE_OK}−${pct(r.tamanho_original, r.tamanho_final)}%</span>`;
    }
    return "";
  }

  function itemHTML(item) {
    const r = item.resultado || {};
    const paginas = item.paginas ? `${item.paginas} ${item.paginas === 1 ? "página" : "páginas"}` : "páginas: ?";
    let extra = "";
    if (item.situacao === "processando") {
      const e = estado.etapa[item.id] || { texto: "Preparando…", progresso: 0.02 };
      extra = `<div class="etapa">${esc(e.texto)}</div><div class="barra"><div style="width:${Math.round(e.progresso * 100)}%"></div></div>`;
    } else if (item.situacao === "concluido") {
      const partes = r.situacao === "dividido" ? ` em ${r.arquivos.length} partes` : "";
      extra = r.situacao === "intacto"
        ? `<div class="resultado"><span>Já estava abaixo do limite. Nada foi alterado.</span></div>`
        : `<div class="resultado"><span class="antes">${mb(r.tamanho_original)}</span><span>→</span><span class="depois">${mb(r.tamanho_final)}</span><span class="ponto">·</span><span>${partes ? "salvo" + partes : "nível " + esc(r.nivel || "")}</span></div>`;
    } else if (item.situacao === "erro") {
      extra = `<div class="erro-texto">${esc(r.erro || "Falha ao processar.")}</div>`;
    }
    const acoes = [];
    if (item.situacao === "concluido") {
      acoes.push(`<button class="botao contorno pequeno" data-acao="conferir">${ICONE_OLHO}Conferir</button>`);
      acoes.push(`<button class="botao icone" data-acao="pasta" title="Abrir pasta">${ICONE_PASTA}</button>`);
    }
    if (item.situacao !== "processando") acoes.push(`<button class="botao icone" data-acao="remover" title="Remover da lista">${ICONE_X}</button>`);
    return `<li class="arquivo" data-id="${item.id}">
      <div class="icone-pdf">${ICONE_PDF}</div>
      <div style="min-width:0">
        <div class="arquivo-nome" title="${esc(item.caminho)}">${esc(item.nome)}</div>
        <div class="arquivo-meta"><span>${paginas}</span><span class="ponto">·</span><span>${mb(item.tamanho)}</span><span class="ponto">·</span>${badgeDe(item)}</div>
        ${extra}
      </div>
      <div class="arquivo-acoes">${acoes.join("")}</div>
    </li>`;
  }

  function renderLista() {
    const itens = estado.itens;
    $("#lista").innerHTML = itens.map(itemHTML).join("");
    document.body.classList.toggle("sem-arquivos", itens.length === 0);
    $("#contagem").textContent = itens.length ? itens.length : "";
    $("#limpar").hidden = !itens.some((i) => i.situacao === "concluido" || i.situacao === "erro");
    renderBotao();
  }

  function renderBotao() {
    const bt = $("#comprimir");
    const naFila = estado.itens.filter((i) => i.situacao === "fila").length;
    const total = estado.itens.filter((i) => i.situacao !== "concluido" && i.situacao !== "erro").length;
    const barra = $("#progresso-geral");
    if (estado.rodando) {
      const feitos = estado.itens.filter((i) => i.rodada && (i.situacao === "concluido" || i.situacao === "erro")).length;
      const daRodada = estado.itens.filter((i) => i.rodada).length || 1;
      const atual = estado.itens.find((i) => i.situacao === "processando");
      const parcial = atual && estado.etapa[atual.id] ? estado.etapa[atual.id].progresso : 0;
      bt.disabled = true;
      bt.innerHTML = `<span class="spinner"></span><span>Comprimindo ${Math.min(feitos + 1, daRodada)} de ${daRodada}…</span>`;
      barra.hidden = false;
      barra.firstElementChild.style.width = Math.round(100 * (feitos + parcial) / daRodada) + "%";
    } else {
      barra.hidden = true;
      bt.disabled = naFila === 0;
      bt.innerHTML = naFila
        ? `<span>Comprimir ${naFila} ${naFila === 1 ? "arquivo" : "arquivos"}</span>`
        : `<span>${total || estado.itens.length ? "Tudo pronto" : "Comprimir"}</span>`;
    }
  }

  function atualizarItem(novo) {
    const i = estado.itens.findIndex((x) => x.id === novo.id);
    const antigo = i >= 0 ? estado.itens[i] : {};
    const item = { ...novo, rodada: antigo.rodada };
    if (i >= 0) estado.itens[i] = item; else estado.itens.push(item);
    const li = $(`#lista [data-id="${novo.id}"]`);
    if (li) li.outerHTML = itemHTML(item); else renderLista();
    $("#limpar").hidden = !estado.itens.some((x) => x.situacao === "concluido" || x.situacao === "erro");
    renderBotao();
  }

  // ------------------------------------------------------------------ eventos do Python
  function log(texto, nivel) {
    const pre = $("#log");
    const linha = document.createElement("span");
    linha.className = nivel || "";
    linha.textContent = texto + "\n";
    pre.appendChild(linha);
    while (pre.childNodes.length > 2000) pre.removeChild(pre.firstChild);
    pre.scrollTop = pre.scrollHeight;
  }

  function toast(texto) {
    const t = $("#toast");
    t.textContent = texto;
    t.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => (t.hidden = true), 3200);
  }

  const app = {
    evento(e) {
      switch (e.tipo) {
        case "itens":
          estado.itens = e.itens.map((n) => ({ ...n, rodada: (estado.itens.find((x) => x.id === n.id) || {}).rodada }));
          renderLista();
          break;
        case "item":
          atualizarItem(e.item);
          if (e.item.situacao !== "processando") destacarEtapa(null);
          break;
        case "etapa": {
          const m = /Nível (\d+)/.exec(e.etapa);
          estado.etapa[e.id] = { texto: e.etapa, progresso: e.progresso };
          destacarEtapa(m ? Number(m[1]) - 1 : estado.niveis.length);
          const item = estado.itens.find((x) => x.id === e.id);
          if (item) atualizarItem(item);
          break;
        }
        case "log":
          log(e.texto, e.nivel);
          break;
        case "fila_concluida":
          estado.rodando = false;
          estado.itens.forEach((i) => (i.rodada = false));
          renderBotao();
          destacarEtapa(null);
          toast(e.erros ? `Concluído: ${e.feitos} arquivo(s), ${e.erros} com erro.` : `Concluído: ${e.feitos} arquivo(s) sem erro.`);
          break;
        case "soltou":
          if (e.ignorados) toast(`${e.ignorados} item(ns) ignorado(s): só PDFs ou pastas com PDFs.`);
          break;
      }
    },
  };
  window.app = app;

  // ------------------------------------------------------------------ visor
  const visor = {
    item: null, parte: 0, versao: "resultado", pagina: 0, total: 1, zoom: null, largura: 595, altura: 842, pedido: 0,

    abrir(item) {
      this.item = item; this.parte = 0; this.versao = "resultado"; this.pagina = 0; this.zoom = null;
      const r = item.resultado;
      $("#visor-titulo").textContent = item.nome;
      $("#visor-partes").innerHTML = r.arquivos.length > 1
        ? r.arquivos.map((a, i) => `<button data-parte="${i}" aria-selected="${i === 0}">Parte ${i + 1} · ${mb(a.tamanho)}</button>`).join("")
        : "";
      this.resumo();
      $("#toast").hidden = true;
      $("#visor").hidden = false;
      this.marcarVersao();
      this.render();
    },
    fechar() { $("#visor").hidden = true; this.item = null; $("#pagina").removeAttribute("src"); estado.api.fechar_previa(); },
    arquivoAtual() {
      const r = this.item.resultado;
      if (this.versao === "original") return { caminho: this.item.caminho, pagina: this.offset() + this.pagina };
      return { caminho: r.arquivos[this.parte].caminho, pagina: this.pagina };
    },
    offset() {
      return this.item.resultado.arquivos.slice(0, this.parte).reduce((s, a) => s + (a.paginas || 0), 0);
    },
    paginasParte() { return this.item.resultado.arquivos[this.parte].paginas || 1; },
    escalaAjuste() {
      const palco = $("#palco");
      return Math.max(0.3, (palco.clientWidth - 56) / this.largura);
    },
    async render() {
      // Uma renderização por vez; pedidos feitos no meio do caminho viram um só, com o estado mais recente.
      if (!this.item) return;
      if (this.ocupado) { this.pendente = true; return; }
      this.ocupado = true;
      try { await this._render(); } finally { this.ocupado = false; }
      if (this.pendente) { this.pendente = false; this.render(); }
    },
    async _render() {
      const pedido = ++this.pedido;
      const { caminho, pagina } = this.arquivoAtual();
      const zoom = this.zoom ?? this.escalaAjuste();
      const dpr = (window.devicePixelRatio || 1) * fatorTexto();
      $("#carregando-pagina").hidden = false;
      const r = await estado.api.renderizar(caminho, pagina, zoom * dpr);
      if (pedido !== this.pedido) return;
      $("#carregando-pagina").hidden = true;
      if (!r.ok) { toast(r.erro); return; }
      this.largura = r.largura; this.altura = r.altura;
      const img = $("#pagina");
      img.src = r.img;
      img.style.width = Math.round(r.largura * zoom) + "px";
      this.total = this.paginasParte();
      $("#pag-info").textContent = `${this.pagina + 1} / ${this.total}`;
      $("#zoom-info").textContent = this.zoom === null ? "Ajustar" : Math.round(zoom * 100) + "%";
      $("#pag-ant").disabled = this.pagina <= 0;
      $("#pag-prox").disabled = this.pagina >= this.total - 1;
    },
    irPara(n) {
      const novo = Math.max(0, Math.min(n, this.paginasParte() - 1));
      if (novo !== this.pagina) { this.pagina = novo; $("#palco").scrollTop = 0; this.render(); }
    },
    ajustarZoom(fator) {
      const atual = this.zoom ?? this.escalaAjuste();
      this.zoom = Math.max(0.25, Math.min(4, Math.round(atual * fator * 20) / 20));
      this.render();
    },
    marcarVersao() {
      $$("[data-versao]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.versao === this.versao)));
    },
    resumo() {
      const it = this.item, r = it.resultado;
      const reducao = pct(r.tamanho_original, r.tamanho_final);
      const largura = (v) => Math.max(2, Math.round((100 * v) / Math.max(r.tamanho_original, 1)));
      const partes = r.arquivos.map((a, i) => `<div class="parte"><span title="${esc(a.caminho)}">${esc(a.nome)}</span><span class="badge mono">${mb(a.tamanho)}</span></div>`).join("");
      const detalhes = [
        r.nivel ? `<span class="badge">Nível ${esc(r.nivel)}</span>` : "",
        r.situacao === "dividido" ? `<span class="badge aviso">${ICONE_TESOURA}Dividido em ${r.arquivos.length}</span>` : "",
        estado.opcoes.fixar_anotacoes ? `<span class="badge">Assinaturas fixadas</span>` : "",
        `<span class="badge">${it.paginas} páginas</span>`,
      ].join("");
      const topo = r.situacao === "intacto"
        ? `<div><h4>Resultado</h4><div class="reducao">Sem alteração</div><p class="texto-suave" style="margin:8px 0 0">O arquivo já estava abaixo do limite e foi mantido como estava.</p></div>`
        : `<div><h4>Redução</h4><div class="reducao">−${reducao}%<small>${mb(r.tamanho_original - r.tamanho_final)} a menos</small></div></div>`;
      $("#resumo").innerHTML = `
        ${topo}
        <div class="comparativo">
          <div class="linha antes"><span>Antes</span><div class="trilho"><div style="width:100%"></div></div><span class="valor">${mb(r.tamanho_original)}</span></div>
          <div class="linha depois"><span>Depois</span><div class="trilho"><div style="width:${largura(r.tamanho_final)}%"></div></div><span class="valor">${mb(r.tamanho_final)}</span></div>
        </div>
        <div class="detalhes">${detalhes}</div>
        <div><h4>${r.arquivos.length > 1 ? "Arquivos gerados" : "Arquivo gerado"}</h4><div class="lista-partes">${partes}</div></div>
        <p class="texto-suave">Use <b>Original</b> no topo para comparar a mesma página antes da compressão.</p>
        <div class="acoes">
          <button class="botao primario" data-resumo="pasta">${ICONE_PASTA}Abrir pasta</button>
          <button class="botao contorno" data-resumo="abrir">Abrir no leitor de PDF</button>
        </div>`;
    },
  };

  // ------------------------------------------------------------------ ligações
  function ligar() {
    $("#soltar").addEventListener("click", () => estado.api.escolher_arquivos());
    $("#soltar").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); estado.api.escolher_arquivos(); } });

    // destaque visual ao arrastar (o Python recebe os caminhos no drop)
    let profundidade = 0;
    document.addEventListener("dragenter", (e) => { e.preventDefault(); profundidade++; $("#soltar").classList.add("ativo"); });
    document.addEventListener("dragleave", () => { if (--profundidade <= 0) { profundidade = 0; $("#soltar").classList.remove("ativo"); } });
    document.addEventListener("dragover", (e) => e.preventDefault());
    document.addEventListener("drop", (e) => { e.preventDefault(); profundidade = 0; $("#soltar").classList.remove("ativo"); });

    $("#lista").addEventListener("click", (e) => {
      const bt = e.target.closest("[data-acao]");
      if (!bt) return;
      const id = bt.closest("[data-id]").dataset.id;
      const item = estado.itens.find((i) => i.id === id);
      if (bt.dataset.acao === "remover") estado.api.remover(id);
      if (bt.dataset.acao === "pasta") estado.api.abrir_pasta(item.resultado.pasta);
      if (bt.dataset.acao === "conferir") visor.abrir(item);
    });
    $("#lista").addEventListener("dblclick", (e) => {
      const li = e.target.closest("[data-id]");
      const item = li && estado.itens.find((i) => i.id === li.dataset.id);
      if (item && item.situacao === "concluido") visor.abrir(item);
    });
    $("#limpar").addEventListener("click", () => estado.api.limpar_concluidos());

    $("#comprimir").addEventListener("click", async () => {
      estado.itens.forEach((i) => (i.rodada = i.situacao === "fila"));
      estado.rodando = true;
      renderBotao();
      const r = await estado.api.iniciar();
      if (!r.ok) { estado.rodando = false; renderBotao(); toast(r.erro); }
      $("#log-card").open = true;
    });

    $$(".switch").forEach((s) => s.addEventListener("click", (e) => {
      e.preventDefault();
      salvar({ [s.dataset.opcao]: s.getAttribute("aria-checked") !== "true" });
    }));
    $$(".opcao").forEach((l) => l.addEventListener("click", (e) => {
      if (e.target.closest(".switch")) return;
      e.preventDefault();
      l.querySelector(".switch").click();
    }));

    const sel = $("#preset");
    sel.innerHTML = Object.keys(estado.presets).map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("") +
      `<option value="__personalizado">Personalizado</option>`;
    sel.addEventListener("change", () => {
      if (sel.value !== "__personalizado") { $("#modelo").value = estado.presets[sel.value]; salvar({ modelo_nome: estado.presets[sel.value] }); }
      else $("#modelo").focus();
    });
    let modeloTimer;
    $("#modelo").addEventListener("input", (e) => {
      const v = e.target.value;
      const preset = Object.entries(estado.presets).find(([, m]) => m === v.trim());
      sel.value = preset ? preset[0] : "__personalizado";
      atualizarPreviaNome(v);
      clearTimeout(modeloTimer);
      modeloTimer = setTimeout(() => salvar({ modelo_nome: v }), 400);
    });

    $$("[data-destino]").forEach((b) => b.addEventListener("click", () => {
      const outra = b.dataset.destino === "outra";
      if (outra && !estado.opcoes.pasta_destino) estado.api.escolher_pasta_destino().then((o) => { estado.opcoes = o; renderOpcoes(); });
      else salvar({ usar_pasta_destino: outra });
    }));
    $("#escolher-destino").addEventListener("click", async () => { estado.opcoes = await estado.api.escolher_pasta_destino(); renderOpcoes(); });

    $$(".tema button").forEach((b) => b.addEventListener("click", () => salvar({ tema: b.dataset.tema })));
    $$(".texto button").forEach((b) => b.addEventListener("click", () => salvar({ tamanho_texto: Number(b.dataset.texto) })));

    // visor
    $$("#visor [data-fechar]").forEach((b) => b.addEventListener("click", () => visor.fechar()));
    $("#pag-ant").addEventListener("click", () => visor.irPara(visor.pagina - 1));
    $("#pag-prox").addEventListener("click", () => visor.irPara(visor.pagina + 1));
    $("#zoom-mais").addEventListener("click", () => visor.ajustarZoom(1.25));
    $("#zoom-menos").addEventListener("click", () => visor.ajustarZoom(0.8));
    $("#zoom-info").addEventListener("click", () => { visor.zoom = null; visor.render(); });
    $$("[data-versao]").forEach((b) => b.addEventListener("click", () => { visor.versao = b.dataset.versao; visor.marcarVersao(); visor.render(); }));
    $("#visor-partes").addEventListener("click", (e) => {
      const b = e.target.closest("[data-parte]");
      if (!b) return;
      visor.parte = Number(b.dataset.parte); visor.pagina = 0;
      $$("#visor-partes button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
      visor.render();
    });
    $("#resumo").addEventListener("click", (e) => {
      const b = e.target.closest("[data-resumo]");
      if (!b || !visor.item) return;
      const r = visor.item.resultado;
      if (b.dataset.resumo === "pasta") estado.api.abrir_pasta(r.pasta);
      if (b.dataset.resumo === "abrir") estado.api.abrir_arquivo(r.arquivos[visor.parte].caminho);
    });
    document.addEventListener("keydown", (e) => {
      if ($("#visor").hidden) return;
      if (e.key === "Escape") visor.fechar();
      else if (e.key === "ArrowRight" || e.key === "PageDown") visor.irPara(visor.pagina + 1);
      else if (e.key === "ArrowLeft" || e.key === "PageUp") visor.irPara(visor.pagina - 1);
      else if (e.key === "+" || e.key === "=") visor.ajustarZoom(1.25);
      else if (e.key === "-") visor.ajustarZoom(0.8);
      else if (e.key === "0") { visor.zoom = null; visor.render(); }
    });
    window.addEventListener("resize", () => { if (visor.item && visor.zoom === null) visor.render(); });
  }

  async function iniciar() {
    estado.api = window.pywebview.api;
    const ini = await estado.api.estado_inicial();
    estado.opcoes = ini.opcoes;
    estado.presets = ini.presets;
    estado.niveis = ini.niveis;
    estado.itens = ini.itens || [];
    document.title = `Compressor de PDF ${ini.versao}`;
    montarEtapas();
    ligar();
    renderOpcoes();
    renderLista();
  }

  aplicarTema();
  if (window.pywebview && window.pywebview.api) iniciar();
  else window.addEventListener("pywebviewready", iniciar, { once: true });
})();

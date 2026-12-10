/* Filtro, busca e ordenação para todas as tabelas (sem depender de internet).
 * Vale para <table> com <thead> e 3+ linhas em <tbody>; para excluir uma tabela: data-sem-filtro.
 * - Clique no cabeçalho: A→Z, Z→A, volta à ordem original (números e % ordenam como número).
 * - Caixa de busca (acentos e maiúsculas não importam) e, nas colunas com poucos tipos de valor
 *   (situação, tendência, componente…), uma lista para filtrar por tipo.
 * - Opera só no que está na página: com “Ocultar nomes” os nomes nem existem no HTML. */
(function () {
  'use strict';
  var estilo = document.createElement('style');
  estilo.textContent = '.tf-bar{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.25rem 0 .5rem}' +
    '.tf-bar input{max-width:16rem}.tf-th{cursor:pointer;user-select:none;white-space:nowrap}' +
    '.tf-th:hover{text-decoration:underline}.tf-seta{font-size:.7em;margin-left:.25em;opacity:.75}' +
    '.tf-filtros select{width:100%;min-width:0;font-size:.68rem;padding:0 .1rem;height:1.45rem;background-image:none;text-overflow:ellipsis}.tf-filtros th{background:#e9e9e9!important;position:static!important;padding:.1rem!important;overflow:hidden}' +
    '@media print{.tf-bar,.tf-filtros{display:none!important}}';
  document.head.appendChild(estilo);

  function norm(s) { return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ').trim(); }
  function texto(td) { return td ? (td.dataset.sort !== undefined ? td.dataset.sort : td.textContent.replace(/\s+/g, ' ').trim()) : ''; }
  function numero(s) {
    var m = /^(-?\d+(?:[.,]\d+)?)\s*(%|º)?$/.exec(s);
    return m ? parseFloat(m[1].replace(',', '.')) : null;
  }
  var collator = new Intl.Collator('pt-BR', {sensitivity: 'base', numeric: true});
  function vazio(s) { return s === '' || s === '–' || s === '-' || s === '—'; }

  function melhorar(tabela) {
    var thead = tabela.tHead, corpo = tabela.tBodies[0];
    if (!thead || !corpo || tabela.hasAttribute('data-sem-filtro') || thead.rows.length !== 1) return;
    var linhas = Array.prototype.slice.call(corpo.rows).filter(function (r) { return !r.querySelector('td[colspan]'); });
    if (linhas.length < 3) return;
    var ths = Array.prototype.slice.call(thead.rows[0].cells);
    if (ths.some(function (th) { return th.colSpan > 1; })) return;
    linhas.forEach(function (r, i) { r._ordem = i; });
    var estado = {col: -1, dir: 0, busca: '', colunas: {}};

    // barra com busca
    var barra = document.createElement('div'); barra.className = 'tf-bar';
    var caixa = document.createElement('input'); caixa.type = 'search'; caixa.className = 'form-control form-control-sm';
    caixa.placeholder = 'Filtrar esta tabela…'; caixa.setAttribute('aria-label', 'Filtrar esta tabela');
    var cont = document.createElement('span'); cont.className = 'small text-muted';
    var limpar = document.createElement('button'); limpar.type = 'button'; limpar.className = 'btn btn-sm btn-outline-secondary';
    limpar.textContent = 'Limpar filtros';
    barra.appendChild(caixa); barra.appendChild(cont); barra.appendChild(limpar);
    var envolve = tabela.closest('.table-responsive') || tabela;
    envolve.parentNode.insertBefore(barra, envolve);

    // linha de filtros por tipo (colunas com poucos valores distintos)
    var linhaFiltro = document.createElement('tr'); linhaFiltro.className = 'tf-filtros';
    var algum = false;
    ths.forEach(function (th, j) {
      var celula = document.createElement('th'); linhaFiltro.appendChild(celula);
      var valores = {};
      linhas.forEach(function (r) { var t = texto(r.cells[j]); if (t && !vazio(t)) valores[t] = true; });
      var lista = Object.keys(valores);
      var comControle = linhas.some(function (r) { return r.cells[j] && r.cells[j].querySelector('input,select,button,textarea'); });
      if (lista.length >= 2 && lista.length <= 14 && lista.length < linhas.length && !comControle &&
          lista.every(function (v) { return v.length <= 45; })) {
        var sel = document.createElement('select'); sel.className = 'form-select form-select-sm';
        sel.setAttribute('aria-label', 'Filtrar por ' + th.textContent.trim());
        var todos = document.createElement('option'); todos.value = ''; todos.textContent = '(todos)'; sel.appendChild(todos);
        lista.sort(collator.compare).forEach(function (v) { var o = document.createElement('option'); o.value = v; o.textContent = v; sel.appendChild(o); });
        sel.addEventListener('change', function () { estado.colunas[j] = sel.value; aplicar(); });
        celula.appendChild(sel); algum = true;
      }
    });
    if (algum) thead.appendChild(linhaFiltro);

    // ordenação pelo cabeçalho
    ths.forEach(function (th, j) {
      if (!th.textContent.trim() || th.classList.contains('no-sort')) return;
      th.classList.add('tf-th'); th.tabIndex = 0; th.title = 'Clique para ordenar (A→Z, Z→A)';
      var seta = document.createElement('span'); seta.className = 'tf-seta'; th.appendChild(seta); th._seta = seta;
      function acionar() {
        estado.dir = estado.col === j ? (estado.dir === 1 ? -1 : estado.dir === -1 ? 0 : 1) : 1;
        estado.col = estado.dir === 0 ? -1 : j;
        ordenar();
      }
      th.addEventListener('click', acionar);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); acionar(); } });
    });

    function comparar(a, b) {
      var ta = texto(a.cells[estado.col]), tb = texto(b.cells[estado.col]);
      var va = vazio(ta), vb = vazio(tb);
      if (va || vb) return va && vb ? 0 : va ? 1 : -1;      // vazios sempre por último
      var na = numero(ta), nb = numero(tb), r;
      r = (na !== null && nb !== null) ? na - nb : collator.compare(ta, tb);
      return r * estado.dir;
    }
    function ordenar() {
      var vis = linhas.slice();
      if (estado.dir === 0) vis.sort(function (a, b) { return a._ordem - b._ordem; });
      else vis.sort(function (a, b) { return comparar(a, b) || (a._ordem - b._ordem); });
      var ancora = corpo.firstChild;
      vis.forEach(function (r) { corpo.insertBefore(r, null); });
      ths.forEach(function (th, j) {
        if (!th._seta) return;
        th._seta.textContent = j === estado.col ? (estado.dir === 1 ? '▲' : '▼') : '';
        th.setAttribute('aria-sort', j === estado.col ? (estado.dir === 1 ? 'ascending' : 'descending') : 'none');
      });
    }
    function aplicar() {
      var termo = norm(estado.busca), n = 0;
      linhas.forEach(function (r) {
        var ok = !termo || norm(r.textContent).indexOf(termo) !== -1;
        if (ok) for (var j in estado.colunas) { if (estado.colunas[j] && texto(r.cells[j]) !== estado.colunas[j]) { ok = false; break; } }
        r.style.display = ok ? '' : 'none'; if (ok) n++;
      });
      cont.textContent = n === linhas.length ? linhas.length + ' linhas' : n + ' de ' + linhas.length + ' linhas';
    }
    caixa.addEventListener('input', function () { estado.busca = caixa.value; aplicar(); });
    limpar.addEventListener('click', function () {
      caixa.value = ''; estado.busca = ''; estado.colunas = {}; estado.col = -1; estado.dir = 0;
      Array.prototype.forEach.call(linhaFiltro.querySelectorAll('select'), function (s) { s.value = ''; });
      ordenar(); aplicar();
    });
    aplicar();
  }

  function iniciar() { Array.prototype.forEach.call(document.querySelectorAll('table'), melhorar); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar); else iniciar();
})();

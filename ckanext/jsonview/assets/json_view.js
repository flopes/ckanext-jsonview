/*
 * Visualização "JSON paginado".
 *
 * Pede ao servidor uma página por vez (rota /dataset/<id>/resource/<rid>/json)
 * e monta cada item como uma árvore que só é construída quando aberta: o
 * navegador nunca recebe nem desenha o arquivo inteiro.
 *
 * Todo conteúdo vindo do arquivo entra no DOM por textContent, nunca por
 * innerHTML.
 */
this.ckan.module('json-view', function ($) {
  'use strict';

  var PREVIA_MAX = 140;       // caracteres do resumo de cada item
  var FILHOS_POR_VEZ = 200;   // chaves/posições desenhadas por clique em "mais"
  var OPCOES_LIMITE = [20, 50, 100, 200, 500];

  function el(tag, classe, texto) {
    var e = document.createElement(tag);
    if (classe) { e.className = classe; }
    if (texto !== undefined && texto !== null) { e.textContent = texto; }
    return e;
  }

  function formatarBytes(n) {
    var unidades = ['B', 'KB', 'MB', 'GB'];
    var i = 0;
    while (n >= 1024 && i < unidades.length - 1) { n /= 1024; i++; }
    return (i === 0 ? n : n.toFixed(1)).toString().replace('.', ',') + ' ' + unidades[i];
  }

  function formatarNumero(n) {
    return n.toLocaleString('pt-BR');
  }

  function tipo(valor) {
    if (valor === null) { return 'null'; }
    if (Array.isArray(valor)) { return 'array'; }
    return typeof valor;
  }

  function previa(valor) {
    var texto;
    try { texto = JSON.stringify(valor); } catch (e) { texto = String(valor); }
    if (texto === undefined) { texto = String(valor); }
    return texto.length > PREVIA_MAX ? texto.slice(0, PREVIA_MAX) + '…' : texto;
  }

  function resumoContainer(valor) {
    if (Array.isArray(valor)) { return '[ ' + valor.length + ' itens ]'; }
    return '{ ' + Object.keys(valor).length + ' chaves }';
  }

  // Valor escalar colorido por tipo.
  function folha(valor) {
    var t = tipo(valor);
    var texto = t === 'string' ? JSON.stringify(valor) : String(valor);
    return el('span', 'jv-' + t, texto);
  }

  // Nó de objeto/lista: <details> cujos filhos só existem depois de aberto.
  function no(rotulo, valor) {
    if (tipo(valor) !== 'object' && tipo(valor) !== 'array') {
      var linha = el('div', 'jv-linha');
      if (rotulo !== null) { linha.appendChild(el('span', 'jv-chave', rotulo)); }
      linha.appendChild(folha(valor));
      return linha;
    }

    var detalhes = el('details', 'jv-no');
    var resumo = el('summary');
    if (rotulo !== null) { resumo.appendChild(el('span', 'jv-chave', rotulo)); }
    resumo.appendChild(el('span', 'jv-resumo', resumoContainer(valor)));
    detalhes.appendChild(resumo);

    var filhos = el('div', 'jv-filhos');
    detalhes.appendChild(filhos);
    var desenhados = false;
    detalhes.addEventListener('toggle', function () {
      if (detalhes.open && !desenhados) {
        desenhados = true;
        desenharFilhos(filhos, valor, 0);
      }
    });
    return detalhes;
  }

  function desenharFilhos(destino, valor, inicio) {
    var ehLista = Array.isArray(valor);
    var chaves = ehLista ? null : Object.keys(valor);
    var total = ehLista ? valor.length : chaves.length;
    var fim = Math.min(total, inicio + FILHOS_POR_VEZ);

    for (var i = inicio; i < fim; i++) {
      var chave = ehLista ? i : chaves[i];
      destino.appendChild(no(ehLista ? '[' + i + ']' : chave, valor[chave]));
    }
    if (fim < total) {
      var mais = el('button', 'jv-mais', 'mostrar mais ' +
        formatarNumero(Math.min(FILHOS_POR_VEZ, total - fim)) + ' de ' +
        formatarNumero(total - fim) + ' restantes');
      mais.type = 'button';
      mais.addEventListener('click', function () {
        destino.removeChild(mais);
        desenharFilhos(destino, valor, fim);
      });
      destino.appendChild(mais);
    }
  }

  return {
    options: {
      url: null,
      caminho: '',
      itens: 50,
      teto: 500,
      download: null
    },

    initialize: function () {
      $.proxyAll(this, /_on/);
      this.offset = 0;
      this.limit = parseInt(this.options.itens, 10) || 50;
      this.teto = parseInt(this.options.teto, 10) || 500;
      // Só texto ou número valem como caminho ("123" vira número no data-*
      // do jQuery). Atributo vazio chega como `true` e ausente como null.
      var c = this.options.caminho;
      this.caminho = (typeof c === 'string' && c !== '') || typeof c === 'number'
        ? String(c) : null;
      this.total = null;
      this.temMais = false;
      this.contando = false;

      this.el.empty();
      this._montarBarra();
      this.conteudo = el('div', 'jsonview-conteudo');
      this.conteudo.setAttribute('aria-live', 'polite');
      this.el[0].appendChild(this.conteudo);

      if (window.self === window.top) {
        // Aberta em "Tela cheia": ocupa a janela em vez da altura do iframe.
        this.el.addClass('jsonview-tela-cheia');
      }
      this._carregar();
    },

    _montarBarra: function () {
      var barra = el('div', 'jsonview-barra');

      this.btnPrimeira = this._botao('«', 'Primeira página', this._onPrimeira);
      this.btnAnterior = this._botao('‹ Anterior', 'Página anterior', this._onAnterior);
      this.btnProxima = this._botao('Próxima ›', 'Próxima página', this._onProxima);
      this.btnUltima = this._botao('»', 'Última página', this._onUltima);
      this.posicao = el('span', 'jsonview-posicao');

      var nav = el('div', 'jsonview-nav');
      [this.btnPrimeira, this.btnAnterior, this.posicao, this.btnProxima, this.btnUltima]
        .forEach(function (b) { nav.appendChild(b); });
      barra.appendChild(nav);

      var ferramentas = el('div', 'jsonview-ferramentas');

      var irForm = el('form', 'jsonview-ir');
      var irRotulo = el('label', null, 'Ir para o item ');
      this.irInput = el('input');
      this.irInput.type = 'number';
      this.irInput.min = '1';
      this.irInput.className = 'jsonview-ir-numero';
      irRotulo.appendChild(this.irInput);
      irForm.appendChild(irRotulo);
      irForm.addEventListener('submit', this._onIr);
      ferramentas.appendChild(irForm);

      var limRotulo = el('label', null, 'Por página ');
      this.limSelect = el('select');
      var opcoes = OPCOES_LIMITE.filter(function (n) { return n <= this.teto; }, this);
      if (opcoes.indexOf(this.limit) === -1) { opcoes.push(this.limit); opcoes.sort(function (a, b) { return a - b; }); }
      opcoes.forEach(function (n) {
        var o = el('option', null, String(n));
        o.value = String(n);
        if (n === this.limit) { o.selected = true; }
        this.limSelect.appendChild(o);
      }, this);
      this.limSelect.addEventListener('change', this._onLimite);
      limRotulo.appendChild(this.limSelect);
      ferramentas.appendChild(limRotulo);

      this.btnExpandir = this._botao('Expandir todos', 'Abrir todos os itens desta página', this._onExpandir);
      ferramentas.appendChild(this.btnExpandir);

      this.btnContar = this._botao('Contar itens', 'Percorre o arquivo inteiro para saber o total', this._onContar);
      this.btnContar.style.display = 'none';
      ferramentas.appendChild(this.btnContar);

      this.linkPagina = el('a', 'jsonview-link', 'JSON desta página');
      this.linkPagina.target = '_blank';
      this.linkPagina.rel = 'noopener';
      this.linkPagina.title = 'Abre a URL paginada, que também pode ser usada por outros sistemas';
      ferramentas.appendChild(this.linkPagina);

      if (this.options.download) {
        var baixar = el('a', 'jsonview-link', 'Baixar arquivo completo');
        baixar.href = this.options.download;
        baixar.target = '_blank';
        baixar.rel = 'noopener';
        ferramentas.appendChild(baixar);
      }

      barra.appendChild(ferramentas);
      this.info = el('div', 'jsonview-info');
      barra.appendChild(this.info);
      this.barra = barra;
      this.el[0].appendChild(barra);
    },

    _botao: function (texto, titulo, aoClicar) {
      var b = el('button', 'jsonview-botao', texto);
      b.type = 'button';
      b.title = titulo;
      b.addEventListener('click', aoClicar);
      return b;
    },

    _url: function (extra) {
      var params = { offset: this.offset, limit: this.limit };
      if (this.caminho !== null) { params.caminho = this.caminho; }
      $.extend(params, extra || {});
      return this.options.url + '?' + $.param(params);
    },

    _carregar: function () {
      var self = this;
      var url = this._url();
      this.linkPagina.href = url;
      this._ocupado(true);
      $.ajax({ url: url, dataType: 'json' })
        .done(function (dados) { self._mostrar(dados); })
        .fail(function (xhr) { self._falha(xhr); })
        .always(function () { self._ocupado(false); });
    },

    _ocupado: function (sim) {
      this.el.toggleClass('jsonview-ocupado', sim);
      this._atualizarBotoes(sim);
    },

    _mostrar: function (dados) {
      this.conteudo.textContent = '';
      this.btnExpandir.textContent = 'Expandir todos';

      if (dados.modo === 'trecho') {
        this.barra.classList.add('jsonview-sem-lista');
        var aviso = dados.erro
          ? 'Não foi possível ler o arquivo como JSON (' + dados.erro + '). Mostrando o início do arquivo.'
          : 'O arquivo não tem uma lista para paginar. ' +
            (dados.truncado ? 'Mostrando o primeiro ' + formatarBytes(dados.texto.length) + ' de ' +
              formatarBytes(dados.tamanho_arquivo) + '; baixe o arquivo para ver o restante.'
                            : 'Mostrando o arquivo inteiro.');
        this.conteudo.appendChild(el('p', 'jsonview-aviso', aviso));
        this.conteudo.appendChild(el('pre', 'jsonview-trecho', dados.texto));
        return;
      }

      this.caminho = dados.caminho;
      this.temMais = dados.tem_mais;
      if (dados.total !== null && dados.total !== undefined) { this.total = dados.total; }

      var partes = [formatarBytes(dados.tamanho_arquivo)];
      partes.push(this.caminho ? 'lista em "' + this.caminho + '"' : 'lista na raiz do arquivo');
      this.info.textContent = partes.join(' · ');

      if (dados.erro) {
        this.conteudo.appendChild(el('p', 'jsonview-aviso jsonview-aviso-erro',
          'O arquivo tem um erro de sintaxe nesta altura: ' + dados.erro +
          '. Os itens abaixo são os que foram lidos antes dele.'));
      }

      if (!dados.itens.length) {
        this.conteudo.appendChild(el('p', 'jsonview-aviso',
          this.offset > 0 ? 'Não há itens a partir desta posição.' : 'A lista está vazia.'));
      }

      var lista = el('ol', 'jsonview-itens');
      lista.start = this.offset + 1;
      dados.itens.forEach(function (item, i) {
        var li = el('li');
        var n = this.offset + i + 1;
        if (tipo(item) === 'object' || tipo(item) === 'array') {
          var d = no('#' + formatarNumero(n), item);
          d.querySelector('.jv-resumo').textContent = previa(item);
          li.appendChild(d);
        } else {
          li.appendChild(no('#' + formatarNumero(n), item));
        }
        lista.appendChild(li);
      }, this);
      this.conteudo.appendChild(lista);
      this.conteudo.scrollTop = 0;

      if (this.total === null && dados.contagem_automatica && !dados.erro && !this.contando) {
        this._contar();
      }
      this._atualizarPosicao(dados.itens.length);
    },

    _falha: function (xhr) {
      var msg = 'Não foi possível carregar esta página do arquivo.';
      if (xhr.responseJSON && xhr.responseJSON.erro) { msg = xhr.responseJSON.erro; }
      this.conteudo.textContent = '';
      this.conteudo.appendChild(el('p', 'jsonview-aviso jsonview-aviso-erro', msg));
    },

    _atualizarPosicao: function (quantos) {
      var texto;
      if (quantos === 0) {
        texto = this.total !== null ? formatarNumero(this.total) + ' itens' : '';
      } else {
        texto = 'Itens ' + formatarNumero(this.offset + 1) + '–' +
          formatarNumero(this.offset + quantos);
        if (this.total !== null) {
          texto += ' de ' + formatarNumero(this.total);
        } else if (this.contando) {
          texto += ' de … (contando)';
        }
      }
      this.posicao.textContent = texto;
      this.ultimaQtd = quantos;
      this.btnContar.style.display =
        (this.total === null && !this.contando && this.temMais) ? '' : 'none';
      this._atualizarBotoes(false);
    },

    _atualizarBotoes: function (ocupado) {
      var noInicio = this.offset === 0;
      this.btnPrimeira.disabled = ocupado || noInicio;
      this.btnAnterior.disabled = ocupado || noInicio;
      this.btnProxima.disabled = ocupado || !this.temMais;
      this.btnUltima.disabled = ocupado || !this.temMais || this.total === null;
    },

    _contar: function () {
      var self = this;
      this.contando = true;
      this._atualizarPosicao(this.ultimaQtd || 0);
      $.ajax({ url: this._url({ contar: 1 }), dataType: 'json' })
        .done(function (dados) { self.total = dados.total; })
        .always(function () {
          self.contando = false;
          self._atualizarPosicao(self.ultimaQtd || 0);
        });
    },

    _irPara: function (offset) {
      this.offset = Math.max(0, offset);
      this._carregar();
    },

    _onPrimeira: function () { this._irPara(0); },
    _onAnterior: function () { this._irPara(this.offset - this.limit); },
    _onProxima: function () { this._irPara(this.offset + this.limit); },
    _onUltima: function () {
      if (this.total === null) { return; }
      this._irPara(Math.floor(Math.max(this.total - 1, 0) / this.limit) * this.limit);
    },

    _onIr: function (evento) {
      evento.preventDefault();
      var n = parseInt(this.irInput.value, 10);
      if (!n || n < 1) { return; }
      // Alinha à página que contém o item pedido.
      this._irPara(Math.floor((n - 1) / this.limit) * this.limit);
    },

    _onLimite: function () {
      this.limit = parseInt(this.limSelect.value, 10);
      this._irPara(Math.floor(this.offset / this.limit) * this.limit);
    },

    _onExpandir: function () {
      var itens = this.conteudo.querySelectorAll('.jsonview-itens > li > details');
      var abrir = Array.prototype.some.call(itens, function (d) { return !d.open; });
      Array.prototype.forEach.call(itens, function (d) { d.open = abrir; });
      this.btnExpandir.textContent = abrir ? 'Recolher todos' : 'Expandir todos';
    },

    _onContar: function () { this._contar(); }
  };
});

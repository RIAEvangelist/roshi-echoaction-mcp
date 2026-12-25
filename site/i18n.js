(function () {
  'use strict';

  var SUPPORTED = ['en', 'es', 'zh', 'ja', 'ko', 'vi', 'ar', 'tl', 'fr', 'de'];
  var RTL = { ar: true };
  var ALIASES = { fil: 'tl' };
  var STORAGE_KEY = 'roshi_echoaction_lang';

  var LABELS = {
    en: {
      dir: 'ltr',
      skip: 'Skip to main content',
      navLabel: 'Primary navigation',
      menuBtn: 'Menu',
      langLabel: 'Language',
      navOverview: 'Overview',
      navTools: 'MCP Tools & CLI',
      navSafety: 'Safety, i18n & Intranet',
      navGithub: 'GitHub ↗',
      heroTitle: 'One Voice. Infinite Impact.',
      toolsH1: '20 MCP Tools, Dual-Mode Transport & CLI',
      toolsAllH2: 'All 20 MCP Tools',
      safetyH1: 'TWiN Compass Safety, 10-Locale i18n & Intranet Hosting',
      capH2: 'Core Capabilities',
      quickH2: 'Quick Start (Hermes, Antigravity, Codex, Claude Code, VS Code & CLI)'
    },
    es: {
      dir: 'ltr',
      skip: 'Ir al contenido principal',
      navLabel: 'Navegación principal',
      menuBtn: 'Menú',
      langLabel: 'Idioma',
      navOverview: 'Resumen',
      navTools: 'Herramientas MCP y CLI',
      navSafety: 'Seguridad, i18n e Intranet',
      navGithub: 'GitHub ↗',
      heroTitle: 'Una Voz. Impacto Infinito.',
      toolsH1: '20 Herramientas MCP, Transporte Dual y CLI',
      toolsAllH2: 'Las 20 Herramientas MCP',
      safetyH1: 'Seguridad TWiN Compass, i18n en 10 Idiomas e Intranet',
      capH2: 'Capacidades Principales',
      quickH2: 'Inicio Rápido (Hermes, Antigravity, Codex, Claude Code, VS Code y CLI)'
    },
    zh: {
      dir: 'ltr',
      skip: '跳至主要内容',
      navLabel: '主导航',
      menuBtn: '菜单',
      langLabel: '语言',
      navOverview: '概览',
      navTools: 'MCP 工具与 CLI',
      navSafety: '安全、多语言与内网',
      navGithub: 'GitHub ↗',
      heroTitle: '一个声音，无限影响。',
      toolsH1: '20 个 MCP 工具、双模式传输与 CLI',
      toolsAllH2: '全部 20 个 MCP 工具',
      safetyH1: 'TWiN Compass 安全护栏、10 语种 i18n 与内网托管',
      capH2: '核心功能',
      quickH2: '快速开始（Hermes、Antigravity、Codex、Claude Code、VS Code 与 CLI）'
    },
    ja: {
      dir: 'ltr',
      skip: 'メインコンテンツへスキップ',
      navLabel: 'メインナビゲーション',
      menuBtn: 'メニュー',
      langLabel: '言語',
      navOverview: '概要',
      navTools: 'MCP ツール＆CLI',
      navSafety: '安全性・多言語・イントラネット',
      navGithub: 'GitHub ↗',
      heroTitle: 'ひとつの声、無限の影響。',
      toolsH1: '20 個の MCP ツール、デュアル転送＆CLI',
      toolsAllH2: '全 20 個の MCP ツール',
      safetyH1: 'TWiN Compass 安全基準・10 言語 i18n・イントラネット',
      capH2: '主な機能',
      quickH2: 'クイックスタート（Hermes / Antigravity / Codex / Claude Code / VS Code / CLI）'
    },
    ko: {
      dir: 'ltr',
      skip: '본문으로 건너뛰기',
      navLabel: '기본 탐색',
      menuBtn: '메뉴',
      langLabel: '언어',
      navOverview: '개요',
      navTools: 'MCP 도구 및 CLI',
      navSafety: '안전, 다국어 및 인트라넷',
      navGithub: 'GitHub ↗',
      heroTitle: '하나의 목소리. 무한한 영향력.',
      toolsH1: '20개 MCP 도구, 이중 전송 및 CLI',
      toolsAllH2: '전체 20개 MCP 도구',
      safetyH1: 'TWiN Compass 안전 원칙, 10개 언어 i18n 및 인트라넷',
      capH2: '핵심 기능',
      quickH2: '빠른 시작 (Hermes, Antigravity, Codex, Claude Code, VS Code 및 CLI)'
    },
    vi: {
      dir: 'ltr',
      skip: 'Chuyển đến nội dung chính',
      navLabel: 'Điều hướng chính',
      menuBtn: 'Menu',
      langLabel: 'Ngôn ngữ',
      navOverview: 'Tổng quan',
      navTools: 'Công cụ MCP & CLI',
      navSafety: 'An toàn, Đa ngữ & Mạng nội bộ',
      navGithub: 'GitHub ↗',
      heroTitle: 'Một Tiếng Nói. Tác Động Vô Hạn.',
      toolsH1: '20 Công Cụ MCP, Truyền Tải Kép & CLI',
      toolsAllH2: 'Tất Cả 20 Công Cụ MCP',
      safetyH1: 'An Toàn TWiN Compass, 10 Ngôn Ngữ & Mạng Nội Bộ',
      capH2: 'Tính Năng Cốt Lõi',
      quickH2: 'Khởi Động Nhanh (Hermes, Antigravity, Codex, Claude Code, VS Code & CLI)'
    },
    ar: {
      dir: 'rtl',
      skip: 'التخطي إلى المحتوى الرئيسي',
      navLabel: 'التنقل الرئيسي',
      menuBtn: 'القائمة',
      langLabel: 'اللغة',
      navOverview: 'نظرة عامة',
      navTools: 'أدوات MCP وواجهة الأوامر',
      navSafety: 'الأمان والترجمة والشبكة المحلية',
      navGithub: 'GitHub ↗',
      heroTitle: 'صوت واحد. أثر لا محدود.',
      toolsH1: '20 أداة MCP ونقل مزدوج وواجهة سطر أوامر',
      toolsAllH2: 'جميع أدوات MCP العشرين',
      safetyH1: 'أمان TWiN Compass ودعم 10 لغات والشبكة الداخلية',
      capH2: 'القدرات الأساسية',
      quickH2: 'البدء السريع (Hermes وAntigravity وCodex وClaude Code وVS Code وCLI)'
    },
    tl: {
      dir: 'ltr',
      skip: 'Lumaktaw sa pangunahing nilalaman',
      navLabel: 'Pangunahing nabigasyon',
      menuBtn: 'Menu',
      langLabel: 'Wika',
      navOverview: 'Buod',
      navTools: 'Mga Tool ng MCP at CLI',
      navSafety: 'Kaligtasan, i18n at Intranet',
      navGithub: 'GitHub ↗',
      heroTitle: 'Isang Tinig. Walang Hanggang Epekto.',
      toolsH1: '20 Tool ng MCP, Dual Transport at CLI',
      toolsAllH2: 'Lahat ng 20 Tool ng MCP',
      safetyH1: 'Kaligtasan ng TWiN Compass, 10-Wika i18n at Intranet',
      capH2: 'Pangunahing Kakayahan',
      quickH2: 'Mabilisang Simula (Hermes, Antigravity, Codex, Claude Code, VS Code at CLI)'
    },
    fr: {
      dir: 'ltr',
      skip: 'Aller au contenu principal',
      navLabel: 'Navigation principale',
      menuBtn: 'Menu',
      langLabel: 'Langue',
      navOverview: 'Aperçu',
      navTools: 'Outils MCP & CLI',
      navSafety: 'Sécurité, i18n & Intranet',
      navGithub: 'GitHub ↗',
      heroTitle: 'Une Voix. Un Impact Infini.',
      toolsH1: '20 Outils MCP, Transport Double & CLI',
      toolsAllH2: 'Les 20 Outils MCP',
      safetyH1: 'Sécurité TWiN Compass, i18n 10 Langues & Intranet',
      capH2: 'Capacités Clés',
      quickH2: 'Démarrage Rapide (Hermes, Antigravity, Codex, Claude Code, VS Code & CLI)'
    },
    de: {
      dir: 'ltr',
      skip: 'Zum Hauptinhalt springen',
      navLabel: 'Hauptnavigation',
      menuBtn: 'Menü',
      langLabel: 'Sprache',
      navOverview: 'Übersicht',
      navTools: 'MCP-Tools & CLI',
      navSafety: 'Sicherheit, i18n & Intranet',
      navGithub: 'GitHub ↗',
      heroTitle: 'Eine Stimme. Unendliche Wirkung.',
      toolsH1: '20 MCP-Tools, Dual-Transport & CLI',
      toolsAllH2: 'Alle 20 MCP-Tools',
      safetyH1: 'TWiN Compass Sicherheit, 10-Sprachen-i18n & Intranet',
      capH2: 'Kernfunktionen',
      quickH2: 'Schnellstart (Hermes, Antigravity, Codex, Claude Code, VS Code & CLI)'
    }
  };

  function normalizeTag(tag) {
    if (!tag || typeof tag !== 'string') return '';
    var cleaned = tag.trim();
    if (!cleaned) return '';
    try {
      if (typeof Intl !== 'undefined' && typeof Intl.Locale === 'function') {
        var loc = new Intl.Locale(cleaned);
        var lang = (loc.language || '').toLowerCase();
        lang = ALIASES[lang] || lang;
        if (SUPPORTED.indexOf(lang) !== -1) return lang;
      }
    } catch (_) {}
    var base = cleaned.toLowerCase().split(/[-_]/)[0];
    base = ALIASES[base] || base;
    return SUPPORTED.indexOf(base) !== -1 ? base : '';
  }

  function detectLocale() {
    try {
      var params = new URLSearchParams(window.location.search || '');
      var qLang = normalizeTag(params.get('lang') || params.get('hl') || '');
      if (qLang) return qLang;
    } catch (_) {}
    try {
      var saved = normalizeTag(window.localStorage.getItem(STORAGE_KEY) || '');
      if (saved) return saved;
    } catch (_) {}
    var navList = [];
    if (Array.isArray(navigator.languages) && navigator.languages.length) {
      navList = navigator.languages;
    } else if (navigator.language) {
      navList = [navigator.language];
    }
    for (var i = 0; i < navList.length; i++) {
      var match = normalizeTag(navList[i]);
      if (match) return match;
    }
    return 'en';
  }

  function applyLocale(lang) {
    var code = SUPPORTED.indexOf(lang) !== -1 ? lang : 'en';
    var copy = LABELS[code] || LABELS.en;
    document.documentElement.lang = code;
    document.documentElement.dir = RTL[code] ? 'rtl' : 'ltr';

    var sel = document.getElementById('site-lang-select');
    if (sel) {
      if (sel.value !== code) sel.value = code;
      sel.setAttribute('aria-label', copy.langLabel);
    }

    var nav = document.querySelector('nav');
    if (nav) nav.setAttribute('aria-label', copy.navLabel);

    var toggle = document.getElementById('nav-toggle');
    if (toggle) toggle.setAttribute('aria-label', copy.menuBtn);

    document.querySelectorAll('[data-i18n]').forEach(function (el) {
      var key = el.getAttribute('data-i18n');
      if (key && copy[key]) {
        el.textContent = copy[key];
      }
    });

    window.__ECHOACTION_I18N__ = {
      lang: code,
      dir: document.documentElement.dir,
      supported: SUPPORTED.slice()
    };
  }

  function initMobileNav() {
    var toggle = document.getElementById('nav-toggle');
    var links = document.getElementById('primary-nav-links');
    if (!toggle || !links) return;
    toggle.addEventListener('click', function () {
      var open = links.classList.toggle('is-open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && links.classList.contains('is-open')) {
        links.classList.remove('is-open');
        toggle.setAttribute('aria-expanded', 'false');
        toggle.focus();
      }
    });
  }

  function init() {
    var initial = detectLocale();
    applyLocale(initial);
    var sel = document.getElementById('site-lang-select');
    if (sel) {
      sel.addEventListener('change', function () {
        var next = normalizeTag(sel.value) || 'en';
        try { window.localStorage.setItem(STORAGE_KEY, next); } catch (_) {}
        applyLocale(next);
      });
    }
    initMobileNav();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

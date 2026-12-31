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

  var EXTRA_STRINGS = {
    en: {
      navSetup: 'Install & Multi-AI',
      setupH1: 'Install & Multi-Client Setup',
      setupLead: "Run Roshi's EchoAction MCP cleanly on any machine via zero-config bootstrap_mcp.py, Python packaging, or Streamable HTTP across Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue, and VS Code.",
      setupInstallTitle: 'Quick Install & Zero-Config Bootstrap',
      setupClientsTitle: 'Multi-Client MCP & Plugin Configuration',
      setupHttpTitle: 'Dual-Mode HTTP Transport & Local PWA Studio',
      setupRegistryTitle: 'Glama, PyPI & MCP Registry Metadata',
    },
    es: {
      navSetup: 'Instalación y Multi-IA',
      setupH1: 'Instalación y Configuración Multi-Cliente',
      setupLead: 'Ejecuta EchoAction MCP localmente mediante bootstrap_mcp.py sin configuración previa, paquete Python o Streamable HTTP en Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue y VS Code.',
      setupInstallTitle: 'Instalación Rápida y Arranque Sin Configuración',
      setupClientsTitle: 'Configuración MCP y Complementos Multi-Cliente',
      setupHttpTitle: 'Transporte HTTP Dual y Estudio PWA Local',
      setupRegistryTitle: 'Metadatos de Glama, PyPI y Registro MCP',
    },
    fr: {
      navSetup: 'Installation & Multi-IA',
      setupH1: 'Installation et Configuration Multi-Clients',
      setupLead: 'Exécutez EchoAction MCP localement avec bootstrap_mcp.py, le paquet Python ou Streamable HTTP sur Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue et VS Code.',
      setupInstallTitle: 'Installation Rapide et Démarrage Sans Configuration',
      setupClientsTitle: 'Configuration MCP et Plugins Multi-Clients',
      setupHttpTitle: 'Transport HTTP Double Mode et Studio PWA Local',
      setupRegistryTitle: 'Métadonnées Glama, PyPI et Registre MCP',
    },
    de: {
      navSetup: 'Installation & Multi-KI',
      setupH1: 'Installation & Multi-Client-Einrichtung',
      setupLead: 'Starten Sie EchoAction MCP lokal per bootstrap_mcp.py, Python-Paket oder Streamable HTTP für Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue und VS Code.',
      setupInstallTitle: 'Schnellinstallation & Zero-Config-Bootstrap',
      setupClientsTitle: 'Multi-Client-MCP & Plugin-Konfiguration',
      setupHttpTitle: 'Dual-Mode-HTTP-Transport & Lokales PWA-Studio',
      setupRegistryTitle: 'Glama-, PyPI- & MCP-Registry-Metadaten',
    },
    vi: {
      navSetup: 'Cài đặt & Đa AI',
      setupH1: 'Cài đặt & Thiết lập Đa Khách hàng',
      setupLead: 'Chạy EchoAction MCP cục bộ qua bootstrap_mcp.py không cần cấu hình, gói Python hoặc Streamable HTTP trên Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue và VS Code.',
      setupInstallTitle: 'Cài đặt nhanh & Khởi chạy tự động',
      setupClientsTitle: 'Cấu hình MCP & Plugin đa nền tảng',
      setupHttpTitle: 'Truyền tải HTTP hai chế độ & PWA cục bộ',
      setupRegistryTitle: 'Siêu dữ liệu Glama, PyPI & MCP Registry',
    },
    zh: {
      navSetup: '安装与多客户端',
      setupH1: '安装与多客户端配置',
      setupLead: '通过零配置 bootstrap_mcp.py、Python 安装包或 Streamable HTTP，在 Antigravity、Hermes、Codex、Claude Code、OpenClaw、goose、Cline、Continue 和 VS Code 中本地运行 EchoAction MCP。',
      setupInstallTitle: '快速安装与零配置引导',
      setupClientsTitle: '多客户端 MCP 与插件配置',
      setupHttpTitle: '双模式 HTTP 传输与本地 PWA 工作室',
      setupRegistryTitle: 'Glama、PyPI 与 MCP 注册表元数据',
    },
    ja: {
      navSetup: '導入とマルチAI設定',
      setupH1: 'インストールとマルチクライアント設定',
      setupLead: 'ゼロ設定の bootstrap_mcp.py、Python パッケージ、または Streamable HTTP で Antigravity、Hermes、Codex、Claude Code、OpenClaw、goose、Cline、Continue、VS Code に EchoAction MCP を導入できます。',
      setupInstallTitle: 'クイック導入とゼロ設定ブートストラップ',
      setupClientsTitle: 'マルチクライアント MCP とプラグイン設定',
      setupHttpTitle: 'デュアルモード HTTP 転送とローカル PWA Studio',
      setupRegistryTitle: 'Glama・PyPI・MCP レジストリのメタデータ',
    },
    ko: {
      navSetup: '설치 및 멀티 AI',
      setupH1: '설치 및 멀티 클라이언트 설정',
      setupLead: '무설정 bootstrap_mcp.py, Python 패키지 또는 Streamable HTTP를 통해 Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue 및 VS Code에서 EchoAction MCP를 로컬 실행하세요.',
      setupInstallTitle: '빠른 설치 및 무설정 부트스트랩',
      setupClientsTitle: '멀티 클라이언트 MCP 및 플러그인 설정',
      setupHttpTitle: '듀얼 모드 HTTP 전송 및 로컬 PWA 스튜디오',
      setupRegistryTitle: 'Glama, PyPI 및 MCP 레지스트리 메타데이터',
    },
    ar: {
      navSetup: 'التثبيت وتعدد المنصات',
      setupH1: 'التثبيت وإعداد العملاء المتعددين',
      setupLead: 'شغّل EchoAction MCP محلياً عبر bootstrap_mcp.py أو حزمة بايثون أو Streamable HTTP عبر Antigravity وHermes وCodex وClaude Code وOpenClaw وgoose وCline وContinue وVS Code.',
      setupInstallTitle: 'التثبيت السريع والبدء التلقائي',
      setupClientsTitle: 'إعداد MCP والإضافات للعملاء المتعددين',
      setupHttpTitle: 'نقل HTTP المزدوج واستوديو PWA المحلي',
      setupRegistryTitle: 'بيانات Glama وPyPI وسجل MCP',
    },
    tl: {
      navSetup: 'Pag-install at Multi-AI',
      setupH1: 'Pag-install at Multi-Client Setup',
      setupLead: 'Patakbuhin nang lokal ang EchoAction MCP gamit ang zero-config bootstrap_mcp.py, Python package, o Streamable HTTP sa Antigravity, Hermes, Codex, Claude Code, OpenClaw, goose, Cline, Continue, at VS Code.',
      setupInstallTitle: 'Mabilisang Pag-install at Zero-Config Bootstrap',
      setupClientsTitle: 'Konpigurasyon ng Multi-Client MCP at Plugin',
      setupHttpTitle: 'Dual-Mode HTTP Transport at Lokal na PWA Studio',
      setupRegistryTitle: 'Metadata ng Glama, PyPI at MCP Registry',
    },
  };

  function applyExtraLocale(loc) {
    var dict = EXTRA_STRINGS[loc] || EXTRA_STRINGS.en;
    document.querySelectorAll('[data-i18n]').forEach(function (el) {
      var key = el.getAttribute('data-i18n');
      if (key && dict[key]) {
        el.textContent = dict[key];
      }
    });
  }

  function init() {
    var initial = detectLocale();
    applyLocale(initial);
    applyExtraLocale(initial);
    var sel = document.getElementById('site-lang-select');
    if (sel) {
      sel.addEventListener('change', function () {
        var next = normalizeTag(sel.value) || 'en';
        try { window.localStorage.setItem(STORAGE_KEY, next); } catch (_) {}
        applyLocale(next);
        applyExtraLocale(next);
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

"""Hot-swappable localization catalog (English default + Simplified Chinese)."""

from __future__ import annotations

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "Hyperliquid Quant Starter",
        "app_subtitle": "Open-Source Monitoring Dashboard & Execution Skeleton",
        "mode_badge": "MOCK DEMO MODE",
        "status_running": "Demo loop running (tick #{tick})",
        "status_paused": "Paused by operator",
        "status_init": "Initializing...",
        "log_startup_title": "Engine started in Mock Demo Mode",
        "log_startup_detail": "Strategy: {strategy}. No API keys required. Language can be switched live without restarting.",
        "log_lang_title": "Language switched",
        "log_lang_detail": "Active UI and backend message language is now {lang_name}.",
        "log_paused_title": "Engine paused",
        "log_paused_detail": "Simulated signal scanning is paused via web dashboard.",
        "log_resumed_title": "Engine resumed",
        "log_resumed_detail": "Simulated signal scanning resumed.",
        "log_signal_long_title": "EMA crossover LONG signal",
        "log_signal_short_title": "EMA crossover SHORT signal",
        "log_signal_flat_title": "Signal neutralized (FLAT)",
        "log_signal_detail": "Fast EMA {fast:.2f} vs Slow EMA {slow:.2f} | Target weight {weight:+.1%}",
        "log_rebalance_title": "Planned {action} order intent",
        "log_rebalance_detail": "{side} {size:.4f} {coin} (~${notional:.2f}) via {style}",
        "log_manual_close_title": "Manual close simulated",
        "log_manual_close_detail": "Position for {coin} flattened in mock state.",
        "err_bad_token": "Invalid control token.",
        "err_bad_lang": "Unsupported language. Use 'en' or 'zh-CN'.",
        "err_no_pos": "No open mock position for {coin}.",
        "lang_name_en": "English",
        "lang_name_zh": "Simplified Chinese (简体中文)",
    },
    "zh-CN": {
        "app_title": "Hyperliquid 量化启动框架",
        "app_subtitle": "开源监控看板与执行引擎骨架",
        "mode_badge": "模拟演示模式",
        "status_running": "演示循环运行中（第 {tick} 轮）",
        "status_paused": "已由控制台暂停",
        "status_init": "正在初始化...",
        "log_startup_title": "引擎已以模拟演示模式启动",
        "log_startup_detail": "当前策略：{strategy}。无需任何 API 私钥；界面与后台日志支持热切换语言，无需重启。",
        "log_lang_title": "语言已热切换",
        "log_lang_detail": "当前界面与后台消息语言已切换为：{lang_name}。",
        "log_paused_title": "引擎已暂停",
        "log_paused_detail": "已通过 Web 控制台暂停模拟信号扫描。",
        "log_resumed_title": "引擎已恢复运行",
        "log_resumed_detail": "模拟信号扫描已恢复。",
        "log_signal_long_title": "EMA 金叉做多信号",
        "log_signal_short_title": "EMA 死叉做空信号",
        "log_signal_flat_title": "信号归零（空仓观望）",
        "log_signal_detail": "快线 EMA {fast:.2f} / 慢线 EMA {slow:.2f} | 目标仓位权重 {weight:+.1%}",
        "log_rebalance_title": "生成 {action} 订单意图",
        "log_rebalance_detail": "{side} {size:.4f} {coin}（约 ${notional:.2f}），路由 {style}",
        "log_manual_close_title": "已执行模拟平仓",
        "log_manual_close_detail": "{coin} 的模拟持仓已在内存中清零。",
        "err_bad_token": "控制密码错误，拒绝执行指令。",
        "err_bad_lang": "不支持的语言，请使用 'en' 或 'zh-CN'。",
        "err_no_pos": "当前没有 {coin} 的模拟持仓。",
        "lang_name_en": "English（英文）",
        "lang_name_zh": "简体中文",
    },
}


def t(key: str, lang: str = "en", **params) -> str:
    """Render a localized string with safe fallback to English."""
    if not key:
        return ""
    table = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    template = table.get(key) or TRANSLATIONS["en"].get(key) or key
    if not params:
        return template
    try:
        return template.format(**params)
    except Exception:
        return template


def lang_display_name(target_lang: str, render_in_lang: str) -> str:
    key = "lang_name_zh" if target_lang == "zh-CN" else "lang_name_en"
    return t(key, render_in_lang)

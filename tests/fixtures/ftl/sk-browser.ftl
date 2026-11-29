### Slovak translation of browser.ftl that passes every structural rule.
### (Model output from prompt v3, brand case forms corrected by hand.)

-brand-short-name =
    { $case ->
       *[nom] Firefox
        [gen] Firefoxu
        [dat] Firefoxu
        [acc] Firefox
        [loc] Firefoxe
        [ins] Firefoxom
    }
    .gender = masculine

newtab-welcome = Vitajte na novej karte

account-greeting = Dobrý deň, { $user }!

tabs-from-site =
    { $count ->
        [one] { $count } karta z { $site }
        [few] { $count } karty z { $site }
        [many] { $count } karty z { $site }
       *[other] { $count } kariet z { $site }
    }

downloads-remaining =
    { $count ->
        [one] { $count } zostávajúce sťahovanie
        [few] { $count } zostávajúce sťahovania
       *[other] { $count } zostávajúcich sťahovaní
    }

file-size =
    { NUMBER($size, maximumFractionDigits: 1) ->
        [one] { NUMBER($size, maximumFractionDigits: 1) } megabajt
        [few] { NUMBER($size, maximumFractionDigits: 1) } megabajty
        [many] { NUMBER($size, maximumFractionDigits: 1) } megabajta
       *[other] { NUMBER($size, maximumFractionDigits: 1) } megabajtov
    }

tabs-closed =
    { $count ->
        [0] Nezavreli sa žiadne karty
        [one] Zatvorila sa jedna karta
        [few] { $count } karty sa zatvorili
       *[other] { $count } kariet sa zatvorilo
    }

update-restart = Reštartujte { -brand-short-name(case: "acc") } pre aktualizáciu

brand-updated =
    { -brand-short-name.gender ->
        [feminine] { -brand-short-name } bola aktualizovaná
       *[masculine] { -brand-short-name } bol aktualizovaný
    }

bookmark-menu-item =
    .label = Pridať do záložiek
    .accesskey = P
    .tooltiptext = Pridať túto stránku do záložiek ({ $shortcut })

privacy-notice = Prečítajte si náš <a data-l10n-name="privacy-link">oznam o ochrane osobných údajov</a> a získajte <strong>podrobnosti</strong>.

about-dialog-title = { newtab-welcome }

shortcut-hint =
    { $platform ->
        [macos] Stlačte Cmd+Shift+T
       *[other] Stlačte Ctrl+Shift+T
    }

nested-select =
    { $platform ->
        [macos]
            { $count ->
                [one] Jedno okno
                [few] { $count } okná
               *[other] { $count } okien
            }
       *[other] Okná: { $count }
    }

last-synced = Posledná synchronizácia: { DATETIME($date, dateStyle: "medium") }

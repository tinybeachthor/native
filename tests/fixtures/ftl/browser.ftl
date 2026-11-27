### Hand-written fixtures modelled on Firefox UI strings.
### Each message exercises one feature of the translation contract.

## Brand

-brand-short-name = Firefox
    .gender = masculine

## Plain text and variables

# Shown on the empty new tab page.
newtab-welcome = Welcome to your new tab

# $user (String) - the account's display name
account-greeting = Hello, { $user }!

# Variables that force reordering in other languages.
# $count (Number) - number of tabs
# $site (String) - host name
tabs-from-site = { $count } tabs from { $site }

## Plurals

# $count (Number) - number of downloads
downloads-remaining =
    { $count ->
        [one] { $count } download remaining
       *[other] { $count } downloads remaining
    }

# NUMBER() selector with formatting options.
# $size (Number) - size in megabytes
file-size =
    { NUMBER($size, maximumFractionDigits: 1) ->
        [one] { NUMBER($size, maximumFractionDigits: 1) } megabyte
       *[other] { NUMBER($size, maximumFractionDigits: 1) } megabytes
    }

# Exact numeric key next to plural categories.
# $count (Number)
tabs-closed =
    { $count ->
        [0] No tabs closed
        [one] One tab closed
       *[other] { $count } tabs closed
    }

## Terms, attributes, markup

update-restart = Restart { -brand-short-name } to update

# Gender select on a term attribute.
brand-updated =
    { -brand-short-name.gender ->
        [feminine] { -brand-short-name } is updated
       *[masculine] { -brand-short-name } is updated
    }

bookmark-menu-item =
    .label = Bookmark This Page
    .accesskey = B
    .tooltiptext = Bookmark this page ({ $shortcut })

privacy-notice = Read our <a data-l10n-name="privacy-link">privacy notice</a> for <strong>details</strong>.

# References another message.
about-dialog-title = { newtab-welcome }

# Non-plural select on a string variable.
# $platform (String)
shortcut-hint =
    { $platform ->
        [macos] Press Cmd+Shift+T
       *[other] Press Ctrl+Shift+T
    }

# Nested selects: plural inside a platform select.
# $platform (String)
# $count (Number)
nested-select =
    { $platform ->
        [macos]
            { $count ->
                [one] One window
               *[other] { $count } windows
            }
       *[other] Windows: { $count }
    }

# Date formatting function.
# $date (Date)
last-synced = Last synced { DATETIME($date, dateStyle: "medium") }

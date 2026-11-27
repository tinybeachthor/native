### Slovak target-side fixture: term with grammatical case forms and gender.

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

update-restart = Ak chcete aktualizovať { -brand-short-name(case: "acc") }, reštartujte ho

downloads-remaining =
    { $count ->
        [one] Zostáva { $count } stiahnutie
        [few] Zostávajú { $count } stiahnutia
        [many] Zostáva { $count } stiahnutia
       *[other] Zostáva { $count } stiahnutí
    }

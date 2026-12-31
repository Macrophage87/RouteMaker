"""Spanish (US) for the server's words shown in Plan and on the road and junction cards (the
owner, 2026-12-31), by the English they translate (`routemaker.lang.es`). Apart from
`lang_es`, whose phrases every language words. Drafted by Claude for review by a native
speaker, in lang_es's style and terms. tests/test_lang_es_plan.py checks every phrase the
code passes to `lang.es` is here, with the same {places}.
"""

ES_PLAN: dict[str, str] = {
    # ---- road and junction cards ----
    # end cards
    # ---- closures, bikeshare and transit notes, server messages ----
    # end closures
    # ---- cue sheets, exports, sign-in and embeds ----
    "Sign in to RouteMaker": "Inicie sesión en RouteMaker",
    "Sign in to save routes and sync settings across devices. RouteMaker keeps only an account"
    " number from the service you pick: no name, email or password.": (
        "Inicie sesión para guardar rutas y sincronizar los ajustes entre dispositivos. RouteMaker"
        " guarda solo un número de cuenta del servicio que elija: ni nombre, ni correo, ni"
        " contraseña."
    ),
    "Sign in with {name}": "Iniciar sesión con {name}",
    "Back to RouteMaker": "Volver a RouteMaker",
    "That {name} sign-in is already linked to another RouteMaker account. Sign in with it and"
    " unlink it there first, or delete that account if it is its only sign-in.": (
        "Ese inicio de sesión de {name} ya está vinculado a otra cuenta de RouteMaker. Inicie"
        " sesión con él y desvincúlelo allí primero, o elimine esa cuenta si es su único inicio"
        " de sesión."
    ),
    "This account already has a {name} sign-in. Unlink it first to link a different one.": (
        "Esta cuenta ya tiene un inicio de sesión de {name}. Desvincúlelo primero para vincular"
        " otro."
    ),
    "This account is not permitted to sign in.": "Esta cuenta no tiene permiso para iniciar sesión.",
    "this account is not permitted to sign in": "esta cuenta no tiene permiso para iniciar sesión",
    "An account keeps at least one sign-in, so this one can't be unlinked.": (
        "Una cuenta conserva al menos un inicio de sesión, así que este no se puede desvincular."
    ),
    "The Android app signs in with Discord only: keep Discord to use this account there.": (
        "La app de Android solo inicia sesión con Discord: conserve Discord para usar esta cuenta"
        " allí."
    ),
    "Sign-in was cancelled or did not finish. Nothing was changed.": (
        "El inicio de sesión se canceló o no terminó. No se cambió nada."
    ),
    "{name} sign-in is not set up on this server.": (
        "El inicio de sesión con {name} no está configurado en este servidor."
    ),
    "Sign-in is not set up on this server. Planning works without it.": (
        "El inicio de sesión no está configurado en este servidor. Puede planear sin él."
    ),
    "Sign-in methods": "Métodos de inicio de sesión",
    "Sign in with any of these to reach the same account. It keeps at least one.": (
        "Inicie sesión con cualquiera de estos para entrar a la misma cuenta. Siempre conserva al"
        " menos uno."
    ),
    "{name}: linked": "{name}: vinculado",
    "{name}: not linked": "{name}: no vinculado",
    "Link": "Vincular",
    "Link {name}": "Vincular {name}",
    "Unlink": "Desvincular",
    "Unlink {name}": "Desvincular {name}",
    # An embedded map (core.route_embed); the ride types as the app names them.
    "This link was turned off by its owner.": "El dueño desactivó este enlace.",
    "This map is no longer available.": "Este mapa ya no está disponible.",
    "Map of the route": "Mapa de la ruta",
    "Open in {app}": "Abrir en {app}",
    "{climb} climb": "{climb} de subida",
    "GPX route": "Ruta GPX",
    "Bike ride": "Recorrido en bicicleta",
    "Trailmaxxing": "Trailmaxxing",
    "Group Ride": "Paseo en grupo",
    "Mass Ride": "Paseo masivo",
    "Mountain Goat": "Cabra montés",
    "Mountain Bike": "Bicicleta de montaña",
    "Gravel": "Grava",
    "Direct": "Directa",
    "Road Bike": "Bicicleta de ruta",
    "Cargo": "Carga",
    "Tandem": "Tándem",
    "E-bike": "Bicicleta eléctrica",
    "Bikeshare": "Bicicleta compartida",
    "Calm": "Tranquila",
    "Own bike plus train or bus": "Bicicleta propia más tren o autobús",
    "Bikeshare plus walk, train or bus": "Bicicleta compartida más caminar, tren o autobús",
    "Rebalance Ride": "Paseo de redistribución",
    "Walk": "Caminar",
    "Walk plus train or bus": "Caminar más tren o autobús",
    "Run": "Correr",
    # end exports
}

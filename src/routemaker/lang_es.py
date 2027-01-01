"""Spanish (US) for the route's sentences, by the English they translate (`routemaker.lang`).

Drafted by Claude for review by a native speaker before it is relied on, the turn phrases
above all. Formal "usted", as the app's own Spanish (frontend/src/i18n/es.ts), and the same
words for the same things: "Gire ligeramente" for a bear, "Manténgase" only to stay on a way
at a fork, "con mucho tráfico" for busy. Units stay as the app writes them (mi, km, ft, m);
LTS and Avoid are the ratings' names. tests/test_lang.py checks every phrase the code passes
is here, with the same {places}.
"""

ES: dict[str, str] = {
    # ---- Turns (describe._ONTO, _STAY, _THEN_ONTO, _ON) ----
    "Left onto {street}": "Gire a la izquierda hacia {street}",
    "Right onto {street}": "Gire a la derecha hacia {street}",
    "Bear left onto {street}": "Gire ligeramente a la izquierda hacia {street}",
    "Bear right onto {street}": "Gire ligeramente a la derecha hacia {street}",
    "Left to stay on {street}": "Gire a la izquierda para seguir en {street}",
    "Right to stay on {street}": "Gire a la derecha para seguir en {street}",
    "Bear left to stay on {street}": "Manténgase a la izquierda para seguir en {street}",
    "Bear right to stay on {street}": "Manténgase a la derecha para seguir en {street}",
    # A turnaround on the way itself (describe.UTURN_DEG), as the app says it ("Dé la vuelta
    # en U.").
    "Make a U-turn on {street}": "Dé la vuelta en U en {street}",
    ", then left onto {street}": ", luego gire a la izquierda hacia {street}",
    ", then right onto {street}": ", luego gire a la derecha hacia {street}",
    ", then bear left onto {street}": ", luego gire ligeramente a la izquierda hacia {street}",
    ", then bear right onto {street}": ", luego gire ligeramente a la derecha hacia {street}",
    "left on {street}": "a la izquierda por {street}",
    "right on {street}": "a la derecha por {street}",
    "bear left on {street}": "ligeramente a la izquierda por {street}",
    "bear right on {street}": "ligeramente a la derecha por {street}",
    ", then {listed}": ", luego {listed}",
    " and ": " y ",
    " and {count} more": " y {count} más",
    " and 1 more turn": " y 1 giro más",
    " and {count} more turns": " y {count} giros más",
    # An unnamed path said with the named one it leads to (describe._toward): "the path
    # to Rock Creek Trail".
    "{way} to {trail}": "{way} que lleva a {trail}",
    "Continue onto {street}": "Continúe por {street}",
    "Continue on {street}": "Siga por {street}",
    "Cross {road}": "Cruce {road}",
    "Take the {nth} exit onto {street} at {circle}": (
        "Tome la {nth} salida hacia {street} en {circle}"
    ),
    "the roundabout": "la rotonda",
    # ---- Where: miles first, metric in brackets ----
    "{mi} to {mi_end} mi ({km} to {km_end} km)": "{mi} a {mi_end} mi ({km} a {km_end} km)",
    "{mi} mi ({km} km), for {ft} ft ({m} m)": "{mi} mi ({km} km), por {ft} ft ({m} m)",
    "at {mi} mi ({km} km)": "en {mi} mi ({km} km)",
    # ---- Stress, facility, surface (the legend's words) ----
    "low stress (LTS 1)": "estrés bajo (LTS 1)",
    "fairly low stress (LTS 2)": "estrés bastante bajo (LTS 2)",
    "busy road (LTS 3)": "calle con mucho tráfico (LTS 3)",
    "heavy traffic (LTS 4)": "tráfico pesado (LTS 4)",
    "Avoid (legal, but best avoided)": "Avoid (permitido, pero mejor evitarlo)",
    "stress not rated": "estrés sin calificar",
    "traffic-free path": "sendero sin tráfico",
    "traffic-free": "sin tráfico",
    "protected bike lane": "carril bici protegido",
    "painted bike lane": "carril bici pintado",
    "unpaved": "sin pavimentar",
    "partly unpaved": "parcialmente sin pavimentar",
    "surface not mapped": "superficie sin mapear",
    "natural-surface trail": "sendero de superficie natural",
    "no street details for this part of the route, stress not rated.": (
        "sin detalles de las calles en esta parte de la ruta, estrés sin calificar."
    ),
    # ---- Junctions ----
    " at a signal": " en un semáforo",
    " at a stop sign": " en una señal de alto",
    " at an all-way stop": " en un alto en todas las direcciones",
    " where cross traffic stops": " donde se detiene el tráfico que cruza",
    ", flashing light, not a signal": ", luz intermitente, no es un semáforo",
    ", no signal mapped": ", sin semáforo en el mapa",
    " (Higher stress junction)": " (intersección de estrés más alto)",
    " (Very high stress junction)": " (intersección de estrés muy alto)",
    " (Higher stress junctions)": " (intersecciones de estrés más alto)",
    " (Very high stress junctions)": " (intersecciones de estrés muy alto)",
    "At {where}: {said}.": "En {where}: {said}.",
    "Cross {what}": "Cruce {what}",
    "Cross a slip lane off {what}": "Cruce un carril de giro de {what}",
    "Left turn across {what}": "Giro a la izquierda cruzando {what}",
    "Right turn off {what}": "Giro a la derecha saliendo de {what}",
    "Left turn onto {what}": "Giro a la izquierda hacia {what}",
    "Right turn onto {what}": "Giro a la derecha hacia {what}",
    "Join {what}": "Incorpórese a {what}",
    "Pass side streets along {what}": "Pase calles laterales a lo largo de {what}",
    "Pass a junction with {what}": "Pase una intersección con {what}",
    "a busy road": "una calle con mucho tráfico",
    "{count} crossings with traffic signals": "{count} cruces con semáforo",
    ", 1 of them a heavy-traffic road (LTS 4)": ", 1 de ellos una calle de tráfico pesado (LTS 4)",
    ", all of them heavy-traffic roads (LTS 4)": ", todos ellos calles de tráfico pesado (LTS 4)",
    ", {count} of them heavy-traffic roads (LTS 4)": (
        ", {count} de ellos calles de tráfico pesado (LTS 4)"
    ),
    # ---- Stops and walks ----
    "Stop {number} at {where}.": "Parada {number} en {where}.",
    "Via point at {where}.": "Punto de paso en {where}.",
    "At {where}: walk your bike here, for {ft} ft ({m} m).": (
        "En {where}: camine con su bicicleta aquí, por {ft} ft ({m} m)."
    ),
    "the busy road": "la calle con mucho tráfico",
    "At {where}: walk your bike on the sidewalk along {road} for {distance}, about {minutes}"
    " min. The road is too busy to ride.": (
        "En {where}: camine con su bicicleta por la acera junto a {road} durante {distance},"
        " unos {minutes} min. La calle tiene demasiado tráfico para circular."
    ),
    # ---- Road hazards (core.route_hazards) ----
    "Cobblestones": "Adoquines",
    "Rails in the road": "Rieles en la calle",
    "Shared with ATVs and dirt bikes": "Compartido con ATV y motos de tierra",
    "Ferry": "Ferry",
    "check times, fare and bike rules": "consulte horarios, tarifa y reglas para bicicletas",
    "a trail permit may be required": "puede requerirse un permiso para el sendero",
    "bumpy, and slippery when wet": "irregulares y resbaladizos cuando están mojados",
    "cross them square on, a wheel can drop into the groove": (
        "crúcelos en ángulo recto, una rueda puede caer en la ranura"
    ),
    "{what} on {road}, {where}: {why}.": "{what} en {road}, {where}: {why}.",
    "an unnamed road": "una calle sin nombre",
    # ---- Climbs (core.hillseek) ----
    "Hors catégorie (HC) climb": "Subida de categoría especial (HC)",
    "Category {category} climb": "Subida de categoría {category}",
    "{n} mile": "{n} milla",
    "{n} miles": "{n} millas",
    "{name}, {mi} ({km} km) at {grade}%, {gain} gained": (
        "{name}, {mi} ({km} km) al {grade}%, {gain} de desnivel"
    ),
    "At {where}: {climb}, to the summit at {summit}.": (
        "En {where}: {climb}, hasta la cima en {summit}."
    ),
    " Mostly unpaved.": " Mayormente sin pavimentar.",
    # ---- Steep grades (routemaker.steep_grades) ----
    "Very steep uphill, up to {pct}%, for {length}.": (
        "Subida muy empinada, hasta el {pct}%, por {length}."
    ),
    "Very steep downhill, up to {pct}%, for {length}.": (
        "Bajada muy empinada, hasta el {pct}%, por {length}."
    ),
    "Steep uphill, up to {pct}%, for {length}.": "Subida empinada, hasta el {pct}%, por {length}.",
    "Steep downhill, up to {pct}%, for {length}.": (
        "Bajada empinada, hasta el {pct}%, por {length}."
    ),
    # ---- Avoid-rated junctions (routemaker.avoid_junctions) ----
    "Avoid-rated junction ahead at {where}": (
        "Intersección calificada Avoid más adelante en {where}"
    ),
    "Riding through it is a really bad idea. Please reconsider your route.": (
        "Pasar por ella es una muy mala idea. Por favor, reconsidere su ruta."
    ),
    # ---- Work zones and closures (routemaker.workzones) ----
    "The road": "La calle",
    " on {road}": " en {road}",
    "{road} marked closed ahead.": "Cierre más adelante en {road}.",
    "Walk through or choose another way.": "Cruce a pie o elija otro camino.",
    "{road} has every lane closed ahead; bike access unclear.": (
        "{road} tiene todos los carriles cerrados más adelante; no está claro si pueden pasar"
        " bicicletas."
    ),
    "Bike lane blocked ahead{on}.": "Carril bici bloqueado más adelante{on}.",
    "Heads-up": "Aviso",
    "Work zone ahead": "Zona de obras más adelante",
    "Source: {source}.": "Fuente: {source}.",
    "Source: {source}, through {date}.": "Fuente: {source}, hasta el {date} inclusive.",
    "Source: {source}, at least through {date}.": "Fuente: {source}, por lo menos hasta el {date} inclusive.",
    "Source: {source}, until {date}.": "Fuente: {source}, hasta el {date}.",
    "Going around a closed road.": "Se rodea una calle cerrada.",
    "Going around a closure on {road}.": "Se rodea un cierre en {road}.",
    # Hunt K1 (2026-11-08), a route through a road the rider marked closed. For native review.
    "The road you marked closed is on this route: no way round it was found.": (
        "La calle que marcó como cerrada está en esta ruta: no se encontró cómo rodearla."
    ),
    " This feed was last read more than 20 minutes ago.": (
        " Esta fuente se leyó por última vez hace más de 20 minutos."
    ),
    " This source was last read more than {span} ago.": (
        " Esta fuente se leyó por última vez hace más de {span}."
    ),
    "{n} hours": "{n} horas",
    "{n} minutes": "{n} minutos",
    "{n} days": "{n} días",
    " You chose to route through it.": " Usted eligió pasar por ella.",
    " No end time is given, so it may still apply on your ride day.": (
        " No tiene hora de fin, así que podría seguir vigente el día de su recorrido."
    ),
    "Work zones could not be checked for this route: {names} not available.": (
        "No se pudieron revisar las zonas de obras de esta ruta: {names} no disponible."
    ),
    "Road closures are not checked in this area: RouteMaker has no closure source here.": "En esta zona no se comprueban los cierres de calles: RouteMaker no tiene aquí ninguna fuente de cierres.",
    "Closures here come only from agency and park websites, checked hourly.": "Aquí los cierres solo vienen de sitios web de agencias y parques, revisados cada hora.",
    "Check before you go: {title} ({source}).": "Revise antes de salir: {title} ({source}).",
    "Work zones are the transportation agencies' own data, read every few minutes. They may be"
    " out of date or wrong, and are not a guarantee the way is open or closed.": (
        "Las zonas de obras son datos de las propias agencias de transporte, leídos cada pocos"
        " minutos. Pueden estar desactualizados o ser incorrectos, y no garantizan que el camino"
        " esté abierto o cerrado."
    ),
    # ---- A transit plan's steps (core.transit Leg.words; routing audit D30). A bike ride is
    # "Vaya en bicicleta", the time on a train or bus "viaje"; a dock is an "estación" as in
    # the app. Line and stop names stay as they are, after their noun: "tren MARC Penn Line".
    "your destination": "su destino",
    "stop {number}": "parada {number}",
    "Ride {m} min to {place}.": "Vaya en bicicleta {m} min hasta {place}.",
    "Ride {m} min.": "Vaya en bicicleta {m} min.",
    "Walk {m} min to the bikeshare dock at {place} and take a classic bike.": (
        "Camine {m} min hasta la estación de bicicletas compartidas {place} y tome una"
        " bicicleta clásica."
    ),
    "Ride the bikeshare bike {m} min and dock it at {place}.": (
        "Vaya en la bicicleta compartida {m} min y devuélvala en {place}."
    ),
    "Walk {m} min to {place}.": "Camine {m} min hasta {place}.",
    "Walk {m} min.": "Camine {m} min.",
    "Run {m} min.": "Corra {m} min.",
    "About {m} min into the station by the elevator.": (
        "Unos {m} min para entrar a la estación, por el ascensor."
    ),
    "No bikes on this train: park yours at {place}.": "No se permiten bicicletas en este tren: deje la suya en {place}.",
    "No bikes on this bus: park yours at {place}.": "No se permiten bicicletas en este autobús: deje la suya en {place}.",
    "No bikes on this ferry: park yours at {place}.": "No se permiten bicicletas en este ferry: deje la suya en {place}.",
    "No bikes on part of this trip: park yours at {place}.": "No se permiten bicicletas en parte de este viaje: deje la suya en {place}.",
    "Park your bike and go in: about {m} min.": "Deje su bicicleta y entre: unos {m} min.",
    "Park your bike: about {m} min.": "Deje su bicicleta: unos {m} min.",
    "About {m} min into the station.": "Unos {m} min para entrar a la estación.",
    "About {m} min out of the station by the elevator.": (
        "Unos {m} min para salir de la estación, por el ascensor."
    ),
    "About {m} min out of the station.": "Unos {m} min para salir de la estación.",
    "Allow {m} min to board.": "Calcule {m} min para embarcar.",
    "Allow {m} min to get off.": "Calcule {m} min para desembarcar.",
    " or ": " o ",
    "bus {name}": "autobús {name}",
    "train {name}": "tren {name}",
    "ferry {name}": "ferry {name}",
    "Put your bike on the front rack of {vehicle}": (
        "Ponga su bicicleta en el portabicicletas delantero del {vehicle}"
    ),
    "Change to {vehicle}": "Cambie al {vehicle}",
    "Board {vehicle}": "Suba al {vehicle}",
    "Take {vehicle}": "Tome el {vehicle}",
    # Stop-by-stop transit (2026-11-02): the way the line runs, by its last stop.
    "{vehicle} toward {place}": "{vehicle} en dirección a {place}",
    "ride {m} min to {place}": "viaje {m} min hasta {place}",
    "ride {m} min": "viaje {m} min",
    "about {m} min wait": "unos {m} min de espera",
    "scheduled": "según horario",
    "live": "en vivo",
    "{board} (first train {time} {source}; {wait}); {ride}.": (
        "{board} (primer tren {time} {source}; {wait}); {ride}."
    ),
    "{board} ({wait}, {source}); {ride}.": "{board} ({wait}, {source}); {ride}.",
    "{board} (every {n} min, {source}; {wait}); {ride}.": (
        "{board} (cada {n} min, {source}; {wait}); {ride}."
    ),
    " from {place}": " desde {place}",
    "{board} at {time} {source}{from}": "{board}, sale {time} {source}{from}",
    # The app takes the arrival clause out once riding (frontend/src/lib/rideTrip.ts
    # withoutSpare): it starts ": llegada " here, as ": you arrive " in English.
    "{head}: you arrive {time}, {spare} min spare; {after}. {ride}.": (
        "{head}: llegada {time}, {spare} min de margen; {after}. {ride}."
    ),
    "no later bus within the hour": "no hay otro autobús en la próxima hora",
    "every {n} min": "cada {n} min",
    "no later train within the hour": "no hay otro tren en la próxima hora",
    "no later ferry within the hour": "no hay otro ferry en la próxima hora",
    "next bus after that: {time} {source}": "siguiente autobús: {time} {source}",
    "next train after that: {time} {source}": "siguiente tren: {time} {source}",
    "next ferry after that: {time} {source}": "siguiente ferry: {time} {source}",
    # ---- A Bikeshare plan's steps and summary (core.bikeshare; routing audit D30) ----
    "Walk {distance} to an e-bike parked outside a dock, and unlock it with the operator's app.": (
        "Camine {distance} hasta una bicicleta eléctrica estacionada fuera de una estación y"
        " desbloquéela con la app del operador."
    ),
    "availability unknown": "disponibilidad desconocida",
    "1 available": "1 disponible",
    "{n} available": "{n} disponibles",
    "Start at the dock at {place}": "Empiece en la estación {place}",
    "Walk {distance} to the dock at {place}": "Camine {distance} hasta la estación {place}",
    ", which is crowded": ", que está llena",
    "{lead}{crowded}, take an e-bike ({count}).": (
        "{lead}{crowded}, tome una bicicleta eléctrica ({count})."
    ),
    "{lead}{crowded}, take a classic bike ({count}).": (
        "{lead}{crowded}, tome una bicicleta clásica ({count})."
    ),
    "Extra fee.": "Cargo adicional.",
    "Extra fee: {price}.": "Cargo adicional: {price}.",
    "Lock it to a public bike rack.": "Asegúrela con candado a un estacionamiento público de bicicletas.",
    "Check the {system} app for shaded no-parking areas.": "Vea en la app de {system} las zonas sombreadas donde no se puede estacionar.",
    "{system} bikes are returned to a dock.": "Las bicicletas de {system} se devuelven en una estación.",
    "Your destination may be outside the {system} service area, so end at a dock.": "Su destino puede estar fuera del área de servicio de {system}; termine en una estación.",
    "Your destination is in a no-parking area for e-bikes, so end at a dock.": "En su destino no se pueden estacionar bicicletas eléctricas; termine en una estación.",
    "A classic bike is returned to a dock.": "Una bicicleta clásica se devuelve en una estación.",
    "Ride {distance} to your destination and leave the e-bike there, outside a dock.": (
        "Vaya en bicicleta {distance} hasta su destino y deje allí la bicicleta eléctrica,"
        " fuera de una estación."
    ),
    "1 free slot": "1 espacio libre",
    "{n} free slots": "{n} espacios libres",
    (
        "Then choose where to dock, from the counts at the dock. "
        "For now the nearest that needs bikes is {place}, {distance} away."
    ): (
        "Luego elija dónde anclar, según los datos del anclaje. "
        "Por ahora, el más cercano que necesita bicicletas es {place}, a {distance}."
    ),
    "Ride {distance} to the dock at {place}{needs} ({slots}).": (
        "Vaya en bicicleta {distance} hasta la estación {place}{needs} ({slots})."
    ),
    "Return the bike, then walk {distance} to your destination.": (
        "Devuelva la bicicleta y luego camine {distance} hasta su destino."
    ),
    "e-bike": "bicicleta eléctrica",
    "classic bike": "bicicleta clásica",
    "about {time} in all": "unos {time} en total",
    # ---- The transit panel (core.transit block, label and the plans' notes; core.transit_live
    # and core.wmata_live's station notes; the 2026-10-29 review). Drafted with the steps' words
    # above; the languages stream reviews them. Dates read "4 de julio".
    "January": "enero",
    "February": "febrero",
    "March": "marzo",
    "April": "abril",
    "May": "mayo",
    "June": "junio",
    "July": "julio",
    "August": "agosto",
    "September": "septiembre",
    "October": "octubre",
    "November": "noviembre",
    "December": "diciembre",
    "{month} {number}": "{number} de {month}",
    "Saturday": "sábado",
    "Sunday": "domingo",
    "{system} is not planned for this date: its installed timetable ends {day}, {year}.": (
        "{system} no se planifica para esta fecha: su horario instalado termina el {day} de {year}."
    ),
    "Only Metro is planned: the other timetables installed cover {first} to {last}, {year}.": (
        "Solo se planifica el Metro: los demás horarios instalados cubren del {first} al {last}"
        " de {year}."
    ),
    "Bikes aren't allowed on Metro today ({day}).": (
        "Hoy no se permiten bicicletas en el Metro ({day})."
    ),
    "No bikes on Metro today ({day}): park at {place}.": "Hoy no se permiten bicicletas en el Metro ({day}): déjela en {place}.",
    "The timetables installed run {first} to {last}: no transit is planned for this date.": (
        "Los horarios instalados van del {first} al {last}: no se planifica transporte público"
        " para esta fecha."
    ),
    "No Metro, train or bus is scheduled between these places at this time: riding the whole"
    " way is the plan.": (
        "No hay Metro, tren ni autobús programado entre estos lugares a esta hora: el plan es ir"
        " en bicicleta todo el camino."
    ),
    "No station that takes a bike is within {distance} of the start: riding the whole way is"
    " the plan.": (
        "No hay ninguna estación que admita bicicletas a menos de {distance} del inicio: el plan"
        " es ir en bicicleta todo el camino."
    ),
    "No station that takes a bike is within {distance} of the destination: riding the whole"
    " way is the plan.": (
        "No hay ninguna estación que admita bicicletas a menos de {distance} del destino: el plan"
        " es ir en bicicleta todo el camino."
    ),
    "Bike and dock availability is unknown right now: the nearest docks are used.": (
        "Ahora no se sabe cuántas bicicletas y espacios hay: se usan las estaciones más cercanas."
    ),
    "You would miss the {time} {source} ({vehicle}) and no later one leaves within the hour:"
    " that trip is left out.": (
        "Perdería el de las {time} {source} ({vehicle}) y no sale otro en la próxima hora: ese"
        " viaje queda fuera."
    ),
    "As walked, you may miss the {time} {source} ({vehicle}), and no later one leaves within"
    " the hour: leave earlier, or plan another way.": (
        "Caminando, puede perder el de las {time} {source} ({vehicle}) y no sale otro en la"
        " próxima hora: salga antes o planifique otra forma de ir."
    ),
    "You would miss the {time} {source} ({vehicle}): planned on the {next} {next_source} instead.": (
        "Perdería el de las {time} {source} ({vehicle}): se planifica con el de las {next}"
        " {next_source}."
    ),
    "Ride the whole way": "En bicicleta todo el camino",
    "Bikeshare the whole way": "En bicicleta compartida todo el camino",
    "Walk the whole way": "A pie todo el camino",
    "walk": "a pie",
    "ride": "en bicicleta",
    "bikeshare": "en bicicleta compartida",
    "bus {routes} to {place}": "autobús {routes} hasta {place}",
    "{system} to {place}": "{system} hasta {place}",
    "{system} to {place} ({routes})": "{system} hasta {place} ({routes})",
    "Holiday: Metro on its {day} timetable.": "Feriado: el Metro, con su horario de {day}.",
    "Holiday: Metro on its {day} timetable, the others on their holiday ones.": "Feriado: el Metro, con su horario de {day}; los demás, con el de feriado.",
    "Holiday: each system on its holiday timetable.": "Feriado: cada sistema, con su horario de feriado.",
    "Holiday, but live trains show Metro on its weekday timetable.": "Feriado, pero los trenes en vivo muestran el Metro con su horario laborable.",
    "You would miss that trip: the best one left is shown.": "Perdería ese viaje: se muestra el mejor de los que quedan.",
    "The trip chosen is no longer scheduled: the quickest is shown.": (
        "El viaje elegido ya no está programado: se muestra el más rápido."
    ),
    "Bikes at {dock} are counted now; check on arrival.": (
        "Las bicicletas en {dock} se cuentan ahora; compruébelo al llegar."
    ),
    "Riding": "Ir en bicicleta",
    "Riding a bikeshare bike": "Ir en bicicleta compartida",
    "About {m} min door to door, by bikeshare.": (
        "Unos {m} min de puerta a puerta, en bicicleta compartida."
    ),
    "About {m} min door to door, riding the whole way.": (
        "Unos {m} min de puerta a puerta, en bicicleta todo el camino."
    ),
    "About {m} min door to door, walking.": "Unos {m} min de puerta a puerta, a pie.",
    "About {m} min, running.": "Unos {m} min, corriendo.",
    "About {m} min door to door, with live departures.": (
        "Unos {m} min de puerta a puerta, con salidas en vivo."
    ),
    "About {m} min door to door, scheduled.": "Unos {m} min de puerta a puerta, según horario.",
    "{how} the whole way is quickest: the quickest transit trip is about {m} min.": (
        "{how} todo el camino es lo más rápido: el viaje en transporte público más rápido tarda"
        " unos {m} min."
    ),
    "{how} the whole way: about {m} min. Transit could save about {saved} min.": (
        "{how} todo el camino: unos {m} min. El transporte público podría ahorrar unos {saved} min."
    ),
    "{how} the whole way is quicker: about {m} min, against about {transit} min with transit.": (
        "{how} todo el camino es más rápido: unos {m} min, frente a unos {transit} min en"
        " transporte público."
    ),
    "{how} the whole way: about {m} min. Transit saves about {saved} min.": (
        "{how} todo el camino: unos {m} min. El transporte público ahorra unos {saved} min."
    ),
    "Elevator out at {station}: carry your bike on the stairs.": (
        "Ascensor fuera de servicio en {station}: lleve su bicicleta por las escaleras."
    ),
    "A street elevator is out at {station}: use another one.": (
        "Un ascensor de la calle está fuera de servicio en {station}: use otro."
    ),
    # A trip point inside a closed site, moved to its gate (core.routing.RESTRICTED_NOTES; the
    # owner, 2026-11-12). Drafted for a native speaker's review.
    "Restricted site. Route starts at the gate.": (
        "Sitio restringido. La ruta empieza en la entrada."
    ),
    "Restricted site. Route ends at the gate.": "Sitio restringido. La ruta termina en la entrada.",
    "Restricted site. Route goes to the gate.": "Sitio restringido. La ruta va a la entrada.",
    # A stop or the end on a road not open to the public (core.routing.NOT_PUBLIC_NOTE; the
    # owner's words, 2026-10-29). Drafted for a native speaker's review.
    "This end point is not typically open to the public, make sure you're authorized to go here.": (
        "Este punto final normalmente no está abierto al público; asegúrese de tener"
        " autorización para ir aquí."
    ),
    # A Mass Ride's point on a street with rails in it (core.mass_rails.RAIL_STREET_NOTE,
    # OWNER-DECISIONS 289). Drafted for a native speaker's review.
    "This point is on a street with streetcar rails in it, which a Mass Ride does not ride "
    "along. The route goes to the nearest cross street.": (
        "Este punto está en una calle con rieles de tranvía, por la que un paseo masivo no"
        " circula. La ruta va a la calle transversal más cercana."
    ),
    "{first} and {last}": "{first} y {last}",
    "{station} is closed (WMATA): every trip here takes a bike through it.": (
        "{station} está cerrada (WMATA): todos los viajes aquí llevan la bicicleta por ella."
    ),
    "{stations} are closed (WMATA): every trip here takes a bike through them.": (
        "{stations} están cerradas (WMATA): todos los viajes aquí llevan la bicicleta por ellas."
    ),
    "{station} is closed (WMATA): trips taking a bike through it are left out.": (
        "{station} está cerrada (WMATA): quedan fuera los viajes que llevan la bicicleta por ella."
    ),
    "{stations} are closed (WMATA): trips taking a bike through them are left out.": (
        "{stations} están cerradas (WMATA): quedan fuera los viajes que llevan la bicicleta por"
        " ellas."
    ),
    # Bikeshare and transit refusals (the 2026-12-02 review, A4).
    "Bikeshare station data is not available right now, so no dock can be chosen. Try again shortly.": "Los datos de las estaciones de bicicleta compartida no están disponibles ahora, así que no se puede elegir ninguna estación. Vuelva a intentarlo en un momento.",
    "No dock with a classic bike near the start has a free dock near the destination, and no transit is in reach on foot or by bikeshare at both ends.": "Ninguna estación con bicicleta clásica cerca del inicio tiene un anclaje libre cerca del destino, y no hay transporte público al alcance a pie ni en bicicleta compartida en ambos extremos.",
    "No dock with an e-bike near the start has a free dock near the destination, and no transit is in reach on foot or by bikeshare at both ends.": "Ninguna estación con bicicleta eléctrica cerca del inicio tiene un anclaje libre cerca del destino, y no hay transporte público al alcance a pie ni en bicicleta compartida en ambos extremos.",
    "Walk {m} min to the bikeshare dock at {place} and take an e-bike.": "Camine {m} min hasta la estación de bicicletas compartidas {place} y tome una bicicleta eléctrica.",
    "No e-bikes.": "No se permiten bicicletas eléctricas.",
    "No motorized bikes.": "No se permiten bicicletas con motor.",
    "E-bikes up to 50 lb (23 kg) only.": "Bicicletas eléctricas: solo de hasta 50 lb (23 kg).",
    "E-bikes up to 50 lb (23 kg) only, in the last car.": "Bicicletas eléctricas: solo de hasta 50 lb (23 kg), en el último vagón.",
    "E-bikes up to 55 lb (25 kg) only.": "Bicicletas eléctricas: solo de hasta 55 lb (25 kg).",
    "E-bikes up to 750 W and 28 mph (45 km/h), UL-listed battery only.": "Bicicletas eléctricas: solo de hasta 750 W y 28 mph (45 km/h), con batería certificada por UL.",
    "Call first about an e-bike.": "Llame antes si lleva una bicicleta eléctrica.",
    "E-bikes cost $35.": "Las bicicletas eléctricas pagan $35.",
    "E-bikes only if they fit the rack.": "Bicicletas eléctricas: solo si caben en el portabicicletas.",
    "E-bikes only if they fit the rack without a strap.": "Bicicletas eléctricas: solo si caben en el portabicicletas sin correa.",
    "E-bikes ride powered off, battery secured.": "Bicicletas eléctricas: apagadas y con la batería bien sujeta.",
    "E-bikes up to 55 lb (25 kg) only; no lead-acid battery.": "Bicicletas eléctricas: solo de hasta 55 lb (25 kg); sin batería de plomo-ácido.",
    "E-bikes with pedals, up to 20 mph (32 km/h) only.": "Bicicletas eléctricas: solo con pedales y de hasta 20 mph (32 km/h).",
    "No dock within {distance} of the destination has a free slot right now. Move the destination.": "Ninguna estación a menos de {distance} del destino tiene un espacio libre ahora. Mueva el destino.",
    "No bikeshare dock is within {distance} of the destination. Move the destination.": "No hay ninguna estación a menos de {distance} del destino. Mueva el destino.",
    "No dock within {distance} of the start has a classic bike right now. Try the other bike type, or move the start.": "Ninguna estación a menos de {distance} del inicio tiene una bicicleta clásica ahora. Pruebe el otro tipo de bicicleta, o mueva el inicio.",
    "No dock within {distance} of the start has an e-bike right now. Try the other bike type, or move the start.": "Ninguna estación a menos de {distance} del inicio tiene una bicicleta eléctrica ahora. Pruebe el otro tipo de bicicleta, o mueva el inicio.",
    "No station has classic bikes to spare right now (none is at least 3/4 full). Try the other bike type, or plain Bikeshare.": "Ninguna estación tiene bicicletas clásicas de sobra ahora (ninguna está llena al menos 3/4). Pruebe el otro tipo de bicicleta, o Bicicleta compartida normal.",
    "No station has e-bikes to spare right now (none is at least 3/4 full). Try the other bike type, or plain Bikeshare.": "Ninguna estación tiene bicicletas eléctricas de sobra ahora (ninguna está llena al menos 3/4). Pruebe el otro tipo de bicicleta, o Bicicleta compartida normal.",
    "No station needs bikes right now (none is at most 1/4 full). Try plain Bikeshare.": "Ninguna estación necesita bicicletas ahora (ninguna está llena como mucho 1/4). Pruebe Bicicleta compartida normal.",
    "No transit is in reach on foot at both ends, and it is too far to walk.": "No hay transporte público al alcance a pie en ambos extremos, y es demasiado lejos para caminar.",
    "Station availability can't be read right now, so there is no telling which stations are crowded. Try Bikeshare, or try again shortly.": "No se puede leer ahora la disponibilidad de las estaciones, así que no se sabe cuáles están llenas. Pruebe Bicicleta compartida, o vuelva a intentarlo en un momento.",
    "The crowded stations and the ones that need bikes are within a few steps of each other, so there is no Rebalance Ride to make. Try plain Bikeshare.": "Las estaciones llenas y las que necesitan bicicletas están a pocos pasos unas de otras, así que no hay Paseo de redistribución que hacer. Pruebe Bicicleta compartida normal.",
    "The dock you chose is no longer in the operator's list. Choose another, or let the plan choose.": "La estación que eligió ya no está en la lista del operador. Elija otra, o deje que el plan elija.",
    "The dock you chose, {place}, {why}. Choose another, or let the plan choose.": "La estación que eligió, {place}, {why}. Elija otra, o deje que el plan elija.",
    "The nearest docks to the start and to the destination are the same, so there is nothing to ride. Walking is the way.": "Las estaciones más cercanas al inicio y al destino son la misma, así que no hay nada que pedalear. Lo mejor es caminar.",
    "There is no way on foot from a dock with a free slot to the destination.": "No hay camino a pie desde una estación con espacio libre hasta el destino.",
    "There is no way on foot from the start to a dock that has a bike.": "No hay camino a pie desde el inicio hasta una estación que tenga bicicleta.",
    "Transit times are not available on this server right now.": "Los horarios de transporte público no están disponibles en este servidor ahora.",
    "has no availability reading": "no tiene lectura de disponibilidad",
    "has no classic bikes right now": "no tiene bicicletas clásicas ahora",
    "has no e-bikes right now": "no tiene bicicletas eléctricas ahora",
    "has no free slots right now": "no tiene espacios libres ahora",
    "has not reported in over 30 minutes, so its count cannot be trusted": "no ha informado en más de 30 minutos, así que su conteo no es fiable",
    "is not in service": "no está en servicio",
    "is not renting bikes right now": "no está prestando bicicletas ahora",
    "is not taking bikes back right now": "no está recibiendo bicicletas ahora",
    "its fill can't be read": "no se puede leer cuán llena está",
    "{pct}% full": "llena al {pct}%",
    "{place} doesn't need bikes right now ({fill}), so it can't end a Rebalance Ride. Choose another, or let the plan choose.": "{place} no necesita bicicletas ahora ({fill}), así que no puede terminar un Paseo de redistribución. Elija otra, o deje que el plan elija.",
    "{place} isn't crowded right now ({fill}), so it can't start a Rebalance Ride. Choose another, or let the plan choose.": "{place} no está llena ahora ({fill}), así que no puede empezar un Paseo de redistribución. Elija otra, o deje que el plan elija.",
    # A party on share bikes (core/bikeshare.py `party`; Stephen, 2026-12-12).
    "doesn't have a bike for everyone in your party right now": "no tiene una bicicleta para cada persona de su grupo ahora",
    "doesn't have a free slot for everyone in your party right now": "no tiene un espacio libre para cada persona de su grupo ahora",
    "No dock within {distance} of the start has {n} e-bikes right now. Try the other bike type, or move the start.": "Ninguna estación a menos de {distance} del inicio tiene {n} bicicletas eléctricas ahora. Pruebe el otro tipo de bicicleta, o mueva el inicio.",
    "No dock within {distance} of the start has {n} classic bikes right now. Try the other bike type, or move the start.": "Ninguna estación a menos de {distance} del inicio tiene {n} bicicletas clásicas ahora. Pruebe el otro tipo de bicicleta, o mueva el inicio.",
    "No dock within {distance} of the destination has {n} free slots right now. Move the destination.": "Ninguna estación a menos de {distance} del destino tiene {n} espacios libres ahora. Mueva el destino.",
    "We have no live counts for {system}. No bike or space when you get there? Press Dock not working.": "No sabemos cuántas bicicletas y espacios hay en {system}. ¿No hay bicicleta o espacio? Pulse La estación no funciona.",
    "Rebalance Ride needs live counts, and we have none for {system}. Try Bikeshare.": "Paseo de redistribución necesita cantidades en vivo y no tenemos las de {system}. Pruebe Bicicleta compartida.",
    "{system} is closed for the season.": "{system} está cerrado por la temporada.",
    "{system} has only e-bikes. Try Bikeshare e-bike.": "{system} solo tiene bicicletas eléctricas. Pruebe Bici eléctrica compartida.",
    "{system} has only classic bikes. Try Bikeshare.": "{system} solo tiene bicicletas clásicas. Pruebe Bicicleta compartida.",
    "{lead}, take an e-bike.": "{lead}, tome una bicicleta eléctrica.",
    "{lead}, take a classic bike.": "{lead}, tome una bicicleta clásica.",
    "Ride {distance} to the dock at {place}.": "Vaya en bicicleta {distance} hasta la estación {place}.",
}

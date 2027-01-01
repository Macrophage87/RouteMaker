/**
 * The ids in lib/report311Sites.ts, in no order that matters: all the app's first load needs of that table, whose names
 * and addresses come with the checklist (lib/report311Checklist.ts; the first-load budget). Its test holds the two to each other.
 */
export const JURISDICTION_IDS: ReadonlySet<string> = new Set(
  `
    dc moco pg baltimore-city baltimore-county howard anne-arundel frederick carroll harford charles arlington
    alexandria fairfax-city falls-church manassas manassas-park md va garrett-county-md allegany-county-md
    washington-county-md calvert-county-md st-marys-county-md queen-annes-county-md kent-county-md talbot-county-md
    caroline-county-md cecil-county-md dorchester-county-md rockville gaithersburg takoma-park frederick-city-md
    annapolis hagerstown cumberland-md frostburg laurel-md college-park bowie greenbelt hyattsville new-carrollton
    westminster-md mount-airy-md aberdeen-md havre-de-grace bel-air easton-md cambridge-md la-plata henrico richmond
    petersburg colonial-heights hopewell charlottesville fredericksburg williamsburg winchester harrisonburg
    newport-news virginia-beach norfolk chesapeake portsmouth danville bristol-va christiansburg hampton poquoson
    leesburg herndon vienna purcellville front-royal warrenton culpeper ashland strasburg woodstock-va dumfries
    bridgewater luray orange-va farmville pa pittsburgh allegheny-county bethel-park monroeville ross-township
    shaler mccandless hampton-township baldwin-borough west-mifflin south-fayette peters-township north-strabane
    cranberry-township hempfield-township murrysville johnstown new-castle indiana-borough wv morgantown
    charles-town de newark-de salisbury-md ocean-city-md roanoke-city huntington-wv wheeling parkersburg beckley
    dover-de somerset-county-md nj ny ct ri ma vt nh me philadelphia reading erie-pa upper-darby bensalem abington
    lancaster-pa bristol-township millcreek haverford harrisburg york-pa altoona trenton cherry-hill camden-nj
    gloucester-township vineland atlantic-city princeton ocean-city-nj burlington-county-nj camden-county-nj
    cape-may-county-nj gloucester-county-nj nyc jersey-city paterson elizabeth-nj edison woodbridge-nj toms-river
    lakewood-nj clifton hoboken hempstead-town islip oyster-bay babylon huntington-ny nassau-county-ny
    suffolk-county-ny westchester-county-ny bergen-county-nj essex-county-nj hudson-county-nj monmouth-county-nj
    sussex-county-nj union-county-nj boston worcester springfield-ma cambridge-ma lowell brockton lynn quincy
    somerville bridgeport hartford waterbury norwalk providence warwick cranston pawtucket manchester-nh nashua
    concord-nh burlington-vt south-burlington portland-me lewiston bangor poughkeepsie buffalo syracuse albany
    schenectady utica troy-ny niagara-falls ithaca kingston-ny amherst-ny cheektowaga allentown bethlehem scranton
    wilkes-barre state-college erie-county-ny monroe-county-ny onondaga-county-ny rensselaer-county-ny
    saratoga-county-ny fl sarasota-county manatee-county charlotte-county lee-county collier-county
    hendry-county glades-county miami-dade sarasota-city venice north-port longboat-key cape-coral fort-myers
    bonita-springs estero fort-myers-beach naples marco-island clewiston south-bay punta-gorda sanibel
    washington-township-gloucester-nj egg-harbor-township galloway-nj pennsauken ewing-nj deptford willingboro
    lawrence-township-mercer-nj west-windsor-nj east-windsor-nj lower-township-nj moorestown medford-nj millville-nj
    middletown-township-bucks manheim-township norristown hampden-township warminster york-township swatara
    east-hempfield warrington-pa montgomery-township-pa upper-moreland lower-providence exeter-township-pa
    upper-providence-montgomery marple west-goshen dover-township-pa pottstown carlisle muhlenberg-township
    west-whiteland lower-allen buckingham-township-pa whitpain lower-southampton phoenixville whitemarsh
    union-nj middletown-nj parsippany wayne-nj howell-nj east-orange bloomfield-nj plainfield-nj sayreville kearny
    linden-nj west-orange livingston-nj fort-lee fair-lawn jackson-nj summit-nj cranford morristown-nj roxbury-nj
    mount-olive-nj new-rochelle mount-vernon-ny north-hempstead long-beach-ny southampton-town clarkstown
    jamestown-ny glens-falls rome-ny clifton-park lawrence-ma framingham haverhill-ma chicopee weymouth revere
    peabody methuen barnstable pittsfield-ma attleboro everett-ma salem-ma westfield-ma leominster fitchburg
    beverly-ma woburn plymouth-ma amherst-ma natick watertown-ma gloucester-ma greenwich-ct fairfield-ct hamden
    meriden milford-ct stratford-ct enfield-ct groton-ct east-providence cumberland-ri south-kingstown newport-ri
    westerly dover-nh salem-nh merrimack-nh keene lebanon-nh essex-vt rutland montpelier auburn-me
    ferguson-township
  `.trim().split(/\s+/),
);

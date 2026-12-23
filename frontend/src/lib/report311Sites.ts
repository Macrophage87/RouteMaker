/** Which website takes a road problem, by place, for the 311 log (lib/report311Log.ts). */
export interface Jurisdiction {
  /** Where it is, as the checklist's heading says it. */
  name: string;
  /** The site's own name, for the button ("Open MC311"). */
  site: string;
  url: string;
  /** One short line under the heading, where the site needs saying (whose roads), else null. */
  note: string | null;
}

const BY_PHONE = "Phone only; number on the page.";

/**
 * The websites, each read 2026-10-20 (the county's or city's own page linking it: DC ouc.dc.gov/page/311-about;
 * Montgomery's road repair page; PG princegeorgescountymd.gov PGC311; Baltimore City baltimorecity.gov/311services;
 * Baltimore County baltimorecountymd.gov/report-problem; Howard's pothole repair page; Anne Arundel's potholes
 * page; Frederick's FCG FixIt; Carroll's See Click Report; Harford's Report a Concern; Charles's See Click
 * Report; Arlington's Online Service Request Tool page; Alexandria alexandriava.gov/Potholes (Alex311 replaced
 * Call.Click.Connect in 2020); City of Fairfax's Report Road Problems; Falls Church's Public Works; Manassas's
 * Public Works; MDOT SHA roads.maryland.gov "Contact Us"; My VDOT). Maryland's counties and Baltimore City
 * take reports for their own roads; Virginia's counties other than Arlington and Henrico have their roads kept by VDOT
 * (fairfaxcounty.gov/transportation/roads-conditions-maintenance, loudoun.gov/3919), so a spot there is
 * VDOT's ("va"), and Virginia's cities keep their own.
 *
 * The rest were read 2026-12-21, for the areas the map had grown to and for Maryland's cities. Every map area
 * needs its own before it goes on (docs/OPERATIONS.md, "When the map grows to a new area"; the owner, 2026-12-21).
 * Where the page takes no report online it gives the number to call.
 */
export const JURISDICTIONS = {
  dc: { name: "Washington, DC", site: "DC 311", url: "https://311.dc.gov/citizen/s/", note: null },
  moco: { name: "Montgomery County", site: "MC311", url: "https://www.montgomerycountymd.gov/department-transportation/request-road-repairs", note: null },
  pg: { name: "Prince George's County", site: "PGC311", url: "https://www.pgc311.com/customer/s/", note: null },
  "baltimore-city": { name: "Baltimore City", site: "Baltimore 311", url: "https://balt311.baltimorecity.gov/citizen/s/", note: null },
  "baltimore-county": { name: "Baltimore County", site: "BaltCo 311", url: "https://www.baltimorecountymd.gov/report-problem", note: "Streetlights go to BGE." },
  howard: { name: "Howard County", site: "Tell HoCo", url: "https://www.howardcountymd.gov/tell-hoco", note: null },
  "anne-arundel": { name: "Anne Arundel County", site: "AA County 311", url: "https://www.aacounty.org/public-works/highways/road-maintenance-services/potholes", note: null },
  frederick: { name: "Frederick County", site: "FCG FixIt", url: "https://www.frederickcountymd.gov/8235/FCG-FixIT", note: null },
  carroll: { name: "Carroll County", site: "See Click Report", url: "https://www.carrollcountymd.gov/scr", note: "Its app takes the report." },
  harford: { name: "Harford County", site: "You Click We Fix", url: "https://harfordcountymd.gov/139/Report-a-Concern", note: null },
  charles: { name: "Charles County", site: "SeeClickReport", url: "https://www.charlescountymd.gov/services/e-services/see-click-report", note: null },
  arlington: { name: "Arlington County", site: "Report a Problem", url: "https://arlingtonva.qscend.com/311/request/add", note: null },
  alexandria: { name: "Alexandria", site: "Alex311", url: "https://alex311.alexandriava.gov/", note: null },
  "fairfax-city": { name: "City of Fairfax", site: "City of Fairfax", url: "https://fairfaxva.gov/government/public-works/streets-division/report-road-problems", note: BY_PHONE },
  "falls-church": { name: "Falls Church", site: "Request Tracker", url: "https://www.fallschurchva.gov/requesttracker.aspx", note: null },
  manassas: { name: "Manassas", site: "Report a Concern", url: "https://user.govoutreach.com/manassascityva/support.php?cmd=shell", note: null },
  "manassas-park": { name: "Manassas Park", site: "Manassas Park", url: "https://www.manassasparkva.gov/how_do_i/report_request/submit_a_public_works_request.php", note: null },
  md: { name: "Maryland state roads", site: "MDOT SHA", url: "https://mdotsha.my.salesforce-sites.com/customercare", note: "For numbered state roads." },
  va: { name: "Virginia (VDOT roads)", site: "My VDOT", url: "https://my.vdot.virginia.gov/", note: "VDOT keeps the roads in most counties." },
  // Maryland
  "garrett-county-md": { name: "Garrett County", site: "Report a Road Problem", url: "https://www.garrettcountymd.gov/public-works/roads/report-road-problem", note: null },
  "allegany-county-md": { name: "Allegany County", site: "Roads Division", url: "https://www.alleganygov.org/313/Roads-Division", note: BY_PHONE },
  "washington-county-md": { name: "Washington County", site: "Report a Roadway Problem", url: "https://www.washco-md.net/highways/report-roadway-problem/", note: null },
  "calvert-county-md": { name: "Calvert County", site: "Contact Us", url: "https://www.calvertcountymd.gov/FormCenter/Contact-Us-Main-Homepage-8/Contact-Us-49", note: null },
  "st-marys-county-md": { name: "St. Mary's County", site: "SM311", url: "https://www.stmaryscountymd.gov/SM311/", note: null },
  "queen-annes-county-md": { name: "Queen Anne's County", site: "Roads Division", url: "https://www.qac.org/375/Roads-Division", note: BY_PHONE },
  "kent-county-md": { name: "Kent County", site: "Report an Issue", url: "https://www.kentcounty.com/government/departments/public_works/report_an_issue.php", note: null },
  "talbot-county-md": { name: "Talbot County", site: "Report a Road Issue", url: "https://forms.talbotcountymd.gov/County/Report-a-Road-Problem", note: null },
  "caroline-county-md": { name: "Caroline County", site: "Request Tracker", url: "https://www.carolinemd.org/430/Public-Works-Complaint-Request", note: null },
  "cecil-county-md": { name: "Cecil County", site: "Cecil DPW Requests", url: "https://cecilcountymd.portal.opengov.com/categories/1080/record-types/6447", note: null },
  "dorchester-county-md": { name: "Dorchester County", site: "Highway Division", url: "https://www.dorchestermd.gov/171/Highway-Division", note: BY_PHONE },
  rockville: { name: "Rockville", site: "Report a Concern", url: "https://www.rockvillemd.gov/services/report-a-concern-or-ask-a-question/", note: null },
  gaithersburg: { name: "Gaithersburg", site: "Request for Service", url: "https://www.gaithersburgmd.gov/services/request-for-service", note: null },
  "takoma-park": { name: "Takoma Park", site: "My TkPk", url: "https://takomaparkmd.gov/services/my-tkpk", note: null },
  "frederick-city-md": { name: "City of Frederick", site: "Frederick 311", url: "https://frederickmd.311.opengov.com/submit", note: null },
  annapolis: { name: "Annapolis", site: "Anna311", url: "https://cityofannapolismd.tylerportico.com/TIM/Portal/portal-home", note: null },
  hagerstown: { name: "Hagerstown", site: "Request Tracker", url: "https://www.hagerstownmd.org/RequestTracker.aspx", note: null },
  "cumberland-md": { name: "Cumberland", site: "Request Tracker", url: "https://www.cumberlandmd.gov/RequestTracker.aspx", note: null },
  frostburg: { name: "Frostburg", site: "Street Department", url: "https://www.frostburgcity.org/1337/Street-Maintenance", note: BY_PHONE },
  "laurel-md": { name: "Laurel", site: "Street Repair", url: "https://www.laurelmd.gov/399/Street-Repair", note: "By phone or email. Streetlights go to BGE." },
  "college-park": { name: "College Park", site: "College Park Connect", url: "https://www.collegeparkmd.gov/338/College-Park-Connect", note: null },
  bowie: { name: "Bowie", site: "Request a Service", url: "https://www.cityofbowie.org/2256/Service-Request", note: null },
  greenbelt: { name: "Greenbelt", site: "Pothole form", url: "https://www.greenbeltmd.gov/FormCenter/Public-Works-11/Potholes-Complaint-Form-83", note: null },
  hyattsville: { name: "Hyattsville", site: "MyHyattsville", url: "https://www.hyattsville.org/765/Request-City-Services", note: null },
  "new-carrollton": { name: "New Carrollton", site: "Request Tracker", url: "https://www.newcarrolltonmd.gov/requesttracker.aspx", note: null },
  "westminster-md": { name: "Westminster", site: "Street Department", url: "https://www.westminstermd.gov/170/Street-Maintenance", note: BY_PHONE },
  "mount-airy-md": { name: "Mount Airy", site: "Service Request Form", url: "https://www.mountairymd.gov/FormCenter/Report-A-Concern-8/Service-Request-Form-55", note: null },
  "aberdeen-md": { name: "Aberdeen", site: "Click-2-Fix", url: "https://aberdeen.maps.arcgis.com/apps/instant/reporter/index.html?appid=2738c47ae10f450a9d7790c8a38f40a5", note: null },
  "havre-de-grace": { name: "Havre de Grace", site: "Public Works", url: "https://havredegracemd.gov/departments/department-public-works/roads-streets-and-city-trees/", note: BY_PHONE },
  "bel-air": { name: "Bel Air", site: "Request Tracker", url: "https://www.belairmd.org/requesttracker.aspx", note: null },
  "easton-md": { name: "Easton", site: "Request Tracker", url: "https://www.eastonmd.gov/RequestTracker.aspx", note: "Streetlights go to Easton Utilities." },
  "cambridge-md": { name: "Cambridge", site: "Street form", url: "https://www.choosecambridge.com/FormCenter/Citizen-Concerns-16/Street-Sign-Lights-Out-77", note: null },
  "la-plata": { name: "La Plata", site: "Request Tracker", url: "https://www.townoflaplata.org/requesttracker.aspx", note: null },
  // Virginia
  henrico: { name: "Henrico County", site: "Henrico Public Works", url: "https://henrico.gov/services/report-a-pothole/", note: null },
  richmond: { name: "Richmond", site: "RVA311", url: "https://www.rva311.com/", note: null },
  petersburg: { name: "Petersburg", site: "City website", url: "https://www.petersburgva.gov/", note: "Choose Report A Concern." },
  "colonial-heights": { name: "Colonial Heights", site: "Report a Concern", url: "https://colonialheightsva.mycusthelp.com/webapp/_rs/supporthome.aspx", note: null },
  hopewell: { name: "Hopewell", site: "Report a Concern", url: "https://www.hopewellva.gov/481/Report-a-Concern", note: null },
  charlottesville: { name: "Charlottesville", site: "MyCville", url: "https://www.charlottesville.gov/1021/Submit-a-MyCville-Service-Request-Online", note: null },
  fredericksburg: { name: "Fredericksburg", site: "Report a Concern", url: "https://www.fredericksburgva.gov/879/Concern-Comment-Compliment", note: null },
  williamsburg: { name: "Williamsburg", site: "Street Division", url: "https://www.williamsburgva.gov/546/Street-Division", note: BY_PHONE },
  winchester: { name: "Winchester", site: "Service Request", url: "https://winchesterva.govqa.us/WEBAPP/_rs/RequestSelect.aspx", note: null },
  harrisonburg: { name: "Harrisonburg", site: "Public Works", url: "https://www.harrisonburgva.gov/contact-public-works", note: BY_PHONE },
  "newport-news": { name: "Newport News", site: "NN 311", url: "https://newportnews-cwiprod.motorolasolutions.com/cwi/select", note: null },
  "virginia-beach": { name: "Virginia Beach", site: "VB311", url: "https://vb311.virginiabeach.gov", note: null },
  norfolk: { name: "Norfolk", site: "MyNorfolk", url: "https://www.mynorfolk.org/", note: null },
  chesapeake: { name: "Chesapeake", site: "City service request", url: "https://www.cityofchesapeake.net/requests", note: null },
  portsmouth: { name: "Portsmouth", site: "Portsmouth Connect", url: "https://seeclickfix.com/web_portal/GULZCKm7VZNa987phSw176cF/issues/map", note: null },
  danville: { name: "Danville", site: "Fix It Danville", url: "https://seeclickfix.com/web_portal/xWpAHixP9wSbcQsSQoKRbjgM/issues/map", note: null },
  "bristol-va": { name: "Bristol", site: "Street maintenance request", url: "https://www.bristolva.org/FormCenter/City-Help-Desk-7/Street-Maintenance-Requests-and-Concern-60", note: null },
  christiansburg: { name: "Christiansburg", site: "Public Works request", url: "https://www.christiansburg.org/forms.aspx?FID=53", note: null },
  hampton: { name: "Hampton", site: "Hampton 311", url: "https://www.hampton.gov/4079/Report", note: null },
  poquoson: { name: "Poquoson", site: "Pothole form", url: "https://www.poquoson-va.gov/FormCenter/Public-Works-7/Potholes-Complaint-Form-48", note: null },
  leesburg: { name: "Leesburg", site: "Report a Problem", url: "https://www.leesburgva.gov/departments/public-works/street-sidewalk-maintenance/report-a-street-or-sidewalk-issue", note: null },
  herndon: { name: "Herndon", site: "Report a Problem", url: "https://www.herndon-va.gov/residents/online-services/report-a-problem", note: null },
  vienna: { name: "Vienna", site: "Vienna Connect", url: "https://www.viennava.gov/residents/make-a-service-request", note: null },
  purcellville: { name: "Purcellville", site: "Citizen Issue Form", url: "https://www.purcellvilleva.gov/FormCenter/Customer-Forms-5/Citizen-Issue-Form-41", note: null },
  "front-royal": { name: "Front Royal", site: "Request Tracker", url: "https://www.frontroyalva.com/RequestTracker.aspx", note: null },
  warrenton: { name: "Warrenton", site: "Traffic/Safety form", url: "https://www.warrentonva.gov/FormCenter/Public-Works-Utilities-6/Town-TrafficSafety-Reporting-69", note: null },
  culpeper: { name: "Culpeper", site: "Public Works", url: "https://www.culpeperva.gov/government/public_services/public_works/index.php", note: BY_PHONE },
  ashland: { name: "Ashland", site: "Request Tracker", url: "https://www.ashlandva.gov/RequestTracker.aspx", note: null },
  strasburg: { name: "Strasburg", site: "YourGOV app", url: "https://www.strasburgva.com/faqs/326", note: "By its app or phone." },
  "woodstock-va": { name: "Woodstock", site: "Streets Department", url: "https://www.woodstockva.gov/130/Streets", note: BY_PHONE },
  dumfries: { name: "Dumfries", site: "Public Works", url: "https://www.dumfriesva.gov/government/departments/public_works/", note: BY_PHONE },
  bridgewater: { name: "Bridgewater", site: "Report a Problem", url: "https://www.bridgewater.town/residents/report_a_problem.php", note: null },
  luray: { name: "Luray", site: "Town Office", url: "https://www.townofluray.com/services-2/public-works", note: BY_PHONE },
  "orange-va": { name: "Orange", site: "Public Works", url: "https://www.townoforangeva.gov/60/Public-Works", note: BY_PHONE },
  farmville: { name: "Farmville", site: "At Your Request", url: "https://www.farmvilleva.com/FormCenter/At-Your-Request-4", note: "Form for streetlights; phone for the rest." },
  // Pennsylvania
  pa: { name: "Pennsylvania state roads", site: "PennDOT", url: "https://customercare.penndot.pa.gov/eCCC/eCCC.nsf", note: "Local roads go to the township or borough." },
  pittsburgh: { name: "Pittsburgh", site: "PGH311", url: "https://pittsburghpa.my.site.com/311/s/", note: null },
  "allegheny-county": { name: "Allegheny County", site: "Road Concern form", url: "https://www.alleghenycounty.us/Projects-and-Initiatives/Public-Works/Submit-Road-or-Bridge-Concern", note: "For county-owned roads." },
  "bethel-park": { name: "Bethel Park", site: "Citizen Action Line", url: "https://www.bethelparkpa.gov/contact/citizen-action-line", note: null },
  monroeville: { name: "Monroeville", site: "SeeClickFix", url: "https://seeclickfix.com/monroeville", note: null },
  "ross-township": { name: "Ross Township", site: "Report a Concern", url: "https://ross.pa.us/398/Report-a-Concern", note: null },
  shaler: { name: "Shaler Township", site: "Request Tracker", url: "https://www.shaler.org/requesttracker.aspx", note: null },
  mccandless: { name: "McCandless", site: "Service Request", url: "https://www.townofmccandless.org/FormCenter/Public-Works-Service-Request-Form-6/Public-Works-Service-Request-47", note: null },
  "hampton-township": { name: "Hampton Township", site: "Request Tracker", url: "https://www.hampton-pa.gov/requesttracker.aspx", note: null },
  "baldwin-borough": { name: "Baldwin Borough", site: "Request Tracker", url: "https://www.baldwinborough.org/requesttracker.aspx", note: null },
  "west-mifflin": { name: "West Mifflin", site: "Report a Problem", url: "https://www.westmifflin.gov/179/Report-a-Problem", note: null },
  "south-fayette": { name: "South Fayette Township", site: "Request Tracker", url: "https://www.southfayettepa.com/RequestTracker.aspx", note: null },
  "peters-township": { name: "Peters Township", site: "PT4me!", url: "https://iframe.publicstuff.com/#?client_id=1475", note: null },
  "north-strabane": { name: "North Strabane Township", site: "Request Tracker", url: "https://www.northstrabanetwp.com/requesttracker.aspx", note: null },
  "cranberry-township": { name: "Cranberry Township", site: "Streets & Fleet", url: "https://www.cranberrytownship.org/209/Street-Fleet-Division", note: null },
  "hempfield-township": { name: "Hempfield Township", site: "Request Tracker", url: "https://www.hempfieldtwp.com/requesttracker.aspx", note: null },
  murrysville: { name: "Murrysville", site: "Request Tracker", url: "https://www.murrysville.com/requesttracker.aspx", note: null },
  johnstown: { name: "Johnstown", site: "Citizen Request", url: "https://johnstownpa.rja.revize.com/forms/14521", note: null },
  "new-castle": { name: "New Castle", site: "Report a Concern", url: "https://www.newcastlepa.org/contact/report-a-concern/", note: null },
  "indiana-borough": { name: "Indiana Borough", site: "Service Request", url: "https://www.indianaboro.com/311", note: "Streetlights go to FirstEnergy." },
  // West Virginia
  wv: { name: "West Virginia state roads", site: "WVDOT", url: "https://webapps.transportation.wv.gov/swat/", note: "The state keeps most roads outside cities." },
  morgantown: { name: "Morgantown", site: "Morgantown 311", url: "https://seeclickfix.com/morgantown", note: null },
  "charles-town": { name: "Charles Town", site: "Request Public Service", url: "https://www.charlestownwv.us/how_do_i/request_public_service.php", note: null },
  // Delaware and Maryland's Eastern Shore (read 2026-12-22; the rest of the new areas' towns come with their sweep)
  de: { name: "Delaware state roads", site: "DelDOT", url: "https://deldot.gov/Traffic/ReportRoadCondition/", note: "DelDOT keeps the roads outside towns." },
  "newark-de": { name: "Newark", site: "Request Tracker", url: "https://newarkde.gov/RequestTracker.aspx", note: null },
  "salisbury-md": { name: "Salisbury", site: "Report an Issue", url: "https://survey123.arcgis.com/share/d1d30fe8cad84e9ea30095882a3a050b", note: null },
  "ocean-city-md": { name: "Ocean City", site: "Report a Problem", url: "https://tocgis.maps.arcgis.com/apps/instant/reporter/index.html?appid=a8873c42aca449228d9c4a622b09db4b", note: null },
  // The rest of Virginia, West Virginia and the Delmarva, second pass (read 2026-12-22)
  "roanoke-city": { name: "Roanoke", site: "Customer Service", url: "https://www.roanokeva.gov/1180", note: BY_PHONE },
  "huntington-wv": { name: "Huntington", site: "Huntington WV 311", url: "https://www.cityofhuntington.com/huntington-wv-311", note: null },
  wheeling: { name: "Wheeling", site: "Wheeling 311", url: "https://www.wheelingwv.gov/311", note: null },
  parkersburg: { name: "Parkersburg", site: "PKB Connect", url: "https://www.parkersburgwv.gov/contact/pkb_connect.php", note: null },
  beckley: { name: "Beckley", site: "Public Works", url: "https://beckley.gov/public-works/", note: BY_PHONE },
  "dover-de": { name: "Dover", site: "Streets", url: "https://www.cityofdover.gov/streets", note: BY_PHONE },
  "somerset-county-md": { name: "Somerset County", site: "Citizen Request Center", url: "https://www.somersetmd.us/citizen_request_center/index.php", note: null },
  // Florida
  fl: { name: "Florida state roads", site: "FDOT", url: "https://www.fdot.gov/info/ects/general-inquiry", note: "District 1; Monroe 6; Broward, Palm Beach 4." },
  "sarasota-county": { name: "Sarasota County", site: "Sarasota County 311", url: "https://sarasotacountyfl.qscend.com/311/request/add", note: null },
  "manatee-county": { name: "Manatee County", site: "Manatee 311", url: "https://manateecountyfl.qscend.com/311/", note: null },
  "charlotte-county": { name: "Charlotte County", site: "Contact Us", url: "https://www.charlottecountyfl.gov/contact/", note: null },
  "lee-county": { name: "Lee County", site: "Lee DOT", url: "https://www.leegov.com/dot/requestforaction", note: null },
  "collier-county": { name: "Collier County", site: "Collier 311", url: "https://colliercountyfl.qscend.com/311/", note: null },
  "hendry-county": { name: "Hendry County", site: "Report an Issue", url: "https://cms.revize.com/revize/apps/revize_psr/public/index.php?client_department_id=373", note: null },
  "glades-county": { name: "Glades County", site: "GoGov Citizen Reporting", url: "https://www.myglades.com/gogov/index.php", note: null },
  "miami-dade": { name: "Miami-Dade County", site: "Miami-Dade 311", url: "https://www.miamidade.gov/global/311/home.page", note: null },
  "sarasota-city": { name: "Sarasota", site: "CoS Click-2-Fix", url: "https://www.sarasotafl.gov/I-Want-to/Report-a-City-issue-with-Click-2-Fix", note: null },
  venice: { name: "Venice", site: "Venice Connect", url: "https://www.venicegov.com/government/city-manager/public-information/seeclickfix", note: null },
  "north-port": { name: "North Port", site: "North Report", url: "https://www.northportfl.gov/City-Government/City-Communications/North-Report", note: null },
  "longboat-key": { name: "Longboat Key", site: "Report a Concern", url: "https://seeclickfix.com/web_portal/y7qRWvKGH9rsEJxK22FtEmDk/issues/map", note: null },
  "cape-coral": { name: "Cape Coral", site: "Cape Coral 311", url: "https://cityofcapecoralfl.tylerportico.com/TIM/Portal/portal-home", note: null },
  "fort-myers": { name: "Fort Myers", site: "FixMyFort", url: "https://fortmyers.gov/1814", note: null },
  "bonita-springs": { name: "Bonita Springs", site: "Citizen Request", url: "https://www.ready311.com/public/request/cityofbonitasprings", note: null },
  estero: { name: "Estero", site: "Public Works form", url: "https://estero-fl.gov/public-works-form/", note: null },
  "fort-myers-beach": { name: "Fort Myers Beach", site: "Report a Concern", url: "https://www.fortmyersbeachfl.gov/1343/Report-a-Concern", note: null },
  naples: { name: "Naples", site: "Citizen Request", url: "https://www.naplesgov.com/streetsstormwater/webform/citizen-request-services-streets-and-stormwater", note: null },
  "marco-island": { name: "Marco Island", site: "Public Works", url: "https://www.cityofmarcoisland.com/publicworks", note: null },
  clewiston: { name: "Clewiston", site: "Pothole form", url: "https://www.clewiston-fl.gov/FormCenter/Public-works-6/Pothole-Report-48", note: null },
  "south-bay": { name: "South Bay", site: "Report a Concern", url: "https://www.southbaycity.com/FormCenter/General-Forms-4/Report-a-Concern-46", note: null },
  "punta-gorda": { name: "Punta Gorda", site: "Right-of-Way", url: "https://www.ci.punta-gorda.fl.us/services/right-of-way", note: "Phone 941-575-5050." },
  sanibel: { name: "Sanibel", site: "Public Works", url: "https://www.mysanibel.com/directory.aspx?did=19", note: BY_PHONE },
} satisfies Record<string, Jurisdiction>;

/** A state road department's: an entry there names no area. */
export const STATE_SITES: ReadonlySet<string> = new Set(["md", "va", "de", "pa", "wv", "fl"]);

/** A jurisdiction's id (core/report_log.py JURISDICTION_IDS); "none": looked up, and none the log names. */
export type WhereId = keyof typeof JURISDICTIONS | "none";

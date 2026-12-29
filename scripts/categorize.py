"""Put every channel into a short, clear set of categories, so things are easy to find.

Run on the merged list:  python scripts/categorize.py in.m3u out.m3u

How it works:
  * Well-named groups (News, Sports, Kids...) map straight to their new name.
  * Catch-all groups (Entertainment, TV Shows, General...) are sorted by keywords in the channel name.
  * TV genres get a "Shows: " prefix; the apps show them inside one "TV shows" folder.
  * Local stations (outside Jax) all go to one "Local" category, listed by state, with the state's
    two-letter code added to the name (e.g. "WSB-TV · GA").
  * Cams sorted by state are moved into cams by kind (Beaches, Cities...).
  * Spanish-language channels go to "En Español"; shopping and religious channels are dropped,
    matching the rest of the build's filters.
Rules are checked top to bottom; the first match wins.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from filters import PAID

def rx(words):
    return re.compile(r"(?:" + words + r")", re.I)

DROP = rx(r"pluto tv (erotica|spicy)|^chili |stingray (franco|nostalgie|souvenirs|le palmares)|en fran[cç]ais|bob l.[ée]ponge|noovo|\bQVC|\bHSN\b|shop ?lc|jewelry|\bTBN\b|christian|his glory|world harvest|end times|his word|"
          r"\bdove tv|blessing|gospel|\bchurch|faith (tv|channel|network)|\bSGTN\b|^TCT$|vida cristiana|"
          r"^daystar|joel osteen|^in touch \+|amazing facts|impact network")
# Street cams of hard-hit neighborhoods: not something to put on a family TV.
DROP_CAMS = rx(r"skid row|kensington")

SPANISH = rx(r"españ|espan|latino|latinx|latinus|telenovela|novel[aí]|\bvix\b|azteca|caso cerrado|cr[ií]menes|"
             r"investigaci[oó]n|^cine |^canal |^mundo |todo familia|sure[ñn]o|estelar|grandes parejas|jajaja|villanos|"
             r"asesinatos|archivos|sangre fr|vida mejor|teve vida|mi raza|camino al cielo|cuando los angeles|"
             r"el se[ñn]or de|ideas en|mas adrenalina|venevisi|vas o no vas|^investiga|jorge ramos|curiosity |"
             r"emoci[oó]n|infantil|lucha libre|^tu (discovery|warner)|competencias|^el pais|canela|cinenanar|bodas|^aventura|envivo|insight tv (mexico|spain)|deportes|estrellatv|^freetv |filmex|naturaleza|ciencia|pitufo|123go|telemundo|pop mexicano|series gratis|cine aventura|zona investig|"
             r"\bgratis\b|feva tv|ES\.TV")

# Name keywords for channels in catch-all groups (and a few overrides for every group).
NAME_RULES = [
    ("Holiday", r"christmas|holiday|hanukkah|\bxmas\b"),
    ("Zen", r"vibes|\bzen\b|stingray (spa|cozy|naturescape|stargaze|cityscapes)|scenery|"
            r"aquarium|loupe|screen dreams|off the air|\bspa\b|omstars|earthtv|\byoga\b|meditat|mindful|"
            r"relaxation|tranquil|serenity|calm (tv|channel)"),
    ("Business & Markets", r"\bmoney\b|black enterprise|bloomberg|market|\bcheddar\b|wine watches"),
    ("Weather", r"weather"),
    ("News", r"^NTD\b|merit street|euronews"),
    ("Sports", r"\bsports?\b|\bwwe\b|\baew\b|\bufc\b|fight|grappling|boxing|golden boy|hoop|homerun|goal tv|"
               r"surf|x games|xtrem|adrenaline|\bvsin\b|cowboy channel|equus|chukker|barça|magnus midtbo|itsf|"
               r"dallas cowboys cheer|dcc:"),
    ("Music", r"music|vevo|\bmtv live|hip ?hop|\bk ?pop|country|blues|vinyl|trace|electric now|live music|"
              r"allhiphop|perform\b"),
    ("World TV", r"afroland|nollywood|naija|bollywood|k-?drama|\bk stories|k-content|k-reality|series k|"
                 r"cj enm|asian|joysauce|filam|diya|omid|pacific island|viki|tvb|mama benz|kung fu|hi-yah|"
                 r"armenia|ukraine|poland|\bocn\b"),
    ("Kids & Family", r"\bkids?\b|kiddo|cartoon|moonbug|ryan|like nastya|caylus|candyjar|hi-5|rainbow ruby|"
                      r"preston|fgteev|unspeakable|tankee|mrbeast|sensical|rapunzel|icarly|dennis the menace|"
                      r"life with derek|degrassi|heartland|wild at heart|jesse james west|ishowspeed"),
    ("Shows: Crime & Mystery", r"crime|60 days in|medical examiner|locked up|mysteria|escape tv|criminal|murder|killer|evil|forensic|cold case|first 48|cops|\bpd\b|"
                               r"jail|police|patrol|trooper|fbi|ncis|csi|detective|mystery|mysteries|"
                               r"perry mason|matlock|law & order|blue bloods|justice|investigat|witness|"
                               r"smuggler|i survived|bounty hunter|repo|cheaters|catch|unsolved|dateline|"
                               r"48 hours|20/20|narcos|chasing criminals|danger vision|caught on tape|"
                               r"midsomer|murdoch|acorn|mhz|silent witness|nash bridges|21 jump|cults|"
                               r"scrambled|i \(almost\)|reelz|living with evil|alfred hitchcock"),
    ("Shows: Horror & Paranormal", r"horror|scream|haunt|ghost|paranormal|fear|monsters|crypt|morbid|"
                                   r"mórbido|shockwave|midnight pulp|beyond the gates|beyond belief|"
                                   r"walking dead|z nation|van helsing|scare tactics|dark matter|"
                                   r"supernatural|fantastic|dungeon|cinevault"),
    ("Shows: Sci-Fi & Fantasy", r"sci-?fi|star trek|doctor who|x-files|twilight zone|alien|farscape|andromeda|"
                                r"charmed|space series|mst3k|mystery science|galxy|jupiter|chrono|mercury|"
                                r"teen wolf|sanctuary|nikita"),
    ("Shows: Westerns", r"western|frontier|cowboy|gunsmoke|rifleman|lone star|grit xtra|heartland channel"),
    ("Cars & Motors", r"\bcars?\b|motor|turbo|speed|top gear|garage|drive\b(?! in)|automotion|choppertown|car chase|"
                      r"test my ride|road renegades|rev and roll|torque|powernation"),
    ("Food & Home", r"food|unchained tv|cook|chef|kitchen|bak(e|ing)|dine|emeril|craftsy|diy|home|house nation|tiny house|"
                    r"this old house|handyman|property|reno|antiques|pickers|pawn|storage wars|hoarders|"
                    r"million dollar listing|homes under"),
    ("Travel & Outdoors", r"travel|bourdain|pursuit channel|xplore|voyage|explor|adventure|outdoor|hunt|fish|boating|wild tv|backcountry|30a|"
                          r"heritage tourism|luxury|yachts|bondi|alaska|life below zero|mountain men|"
                          r"ice road|swamp people|wicked tuna|ax men|survive|alone by|tough jobs|dust\b|"
                          r"jackson hole|vegas life|vegas tonight"),
    ("Nature & Animals", r"nature|animal|wild|pets?\b|\bdog|paws|bark tv|dinos|earthday|real wild|love nature|"
                         r"wildlife|unleashed"),
    ("Documentary & History", r"docu|vice\b|real disaster|history|science|space|nasa|ancient aliens|mythbusters|unxplained|"
                              r"curiosity|ted\b|pbs|national geographic|explainer|why files|true history|"
                              r"american stories|untold|smithsonian|byu tv|learn|edu|tony robbins"),
    ("Movies", r"movie|film|cinema|cine\b|\bflix|miramax|hunger games|at the movies|asylum|drive in|"
               r"icon film|shout! factory|my time|her movies|best (action|thriller|drama)|universal action|"
               r"all action|action|\bawe\b|grit|comet|charge"),
    ("Shows: Game Shows & Talk", r"game show|price is right|family feud|deal|wheel|jeopardy|quiz|buzzr|"
                                 r"supermarket sweep|name game|america says|fool us|wipeout|masked singer|"
                                 r"got talent|talk|dr\.? phil|drew barrymore|graham norton|johnny carson|"
                                 r"ed sullivan|judge|court|hot bench|nosey|confess|doctors|paternity|"
                                 r"hot ones|tmz|young hollywood|shade room|celebrity|tony robbins|"
                                 r"the loop|love 2 hate|challenge accepted|impossible quiz|baggage"),
    ("Shows: Classic TV", r"classic|retro|vintage|flashback|happy days|three's company|cheers|frasier|"
                          r"family ties|married with|leave it to|dick van dyke|addams|stooges|nanny|"
                          r"highway to heaven|baywatch|90210|dynasty|jag\b|mission impossible|bob ross|"
                          r"tvs |tv land|antenna|me ?tv|catchy|buzzr|third watch|felicity|dawson|"
                          r"party of five|wild 'n out|madtv|perry|anger management|are we there yet|"
                          r"the conners|las vegas\b|nip/tuck|weeds|drop dead diva|jane the virgin|"
                          r"designated survivor|chicago med|house$|doc martin|mcleod|wildfire|"
                          r"bold and the beautiful|cw (forever|gold)|the cw"),
    ("Shows: Reality", r"reality|chaos on cam|grind hard|real housewives|bravo|jersey shore|acapulco shore|catfish|bad girls|"
                       r"love & hip hop|black ink|braxton|little women|dance moms|bring it|survivor|"
                       r"big brother|amazing race|top model|project runway|love island|dating|married|"
                       r"wedding|bride|say yes|love & marriage|four in a bed|come dine|undercover boss|"
                       r"bar rescue|kitchen nightmares|hell's kitchen|iron chef|top chef|fear factor|"
                       r"intervention|dog whisperer|duck dynasty|dhar mann|people are awesome|"
                       r"ridiculousness|unscripted|nothing scripted|strangely addicting|battlebots|"
                       r"the challenge|hills|growing up|vh1|we ?tv|mtv|celine dept|bounce|"
                       r"forged in fire|curse of oak island|deal zone|always funny|lol!|tosh"),
    ("Shows: Comedy", r"comedy|funny|laugh|adult swim|tim and eric|eric andre|black jesus|stand-?up|"
                      r"retro black laughs|sitcom"),
    ("Shows: Drama", r"drama|romance|heart|feel good|love\b|generation|stories|series|soap|novel|"
                     r"hometown|royal|military|lives\b|herSphere|blossom|crime thrillher|thriller|"
                     r"the walking|edgy|urban|stash|allblk|bet\b|tyler perry|tv one|thegrio|"
                     r"in the black|tensions|feel|sweet escapes|bbc (drama|home)|filmrise|"
                     r"amc presents|stories by amc|encore|ion\b|insp|great entertainment|"
                     r"logo|revry|spark|xumo|samsung|local now|vice|complex|creator|fast tv|"
                     r"awe|nbc$|the cw$|cc-tv|pixl|clarity|rvtv|tvs|ccx|"),
]
NAME_RULES = [(cat, rx(words.strip("|"))) for cat, words in NAME_RULES]

FOOD_AND_HOME = [(c, rx(w)) for c, w in [
    ("Travel & Outdoors", r"bbc travel|pbs travel|journy tv|superyacht tv|xumo free travel"),
    ("Nature & Animals", r"^dog tv$|friends of felines"),
    ("Business & Markets", r"^biz tv$"),
    ("Shows: Game Shows & Talk", r"cutlers court|divorce court|dr\. phil|price is right"),
    ("Shows: Comedy", r"funniest home videos"),
    ("Sports", r"in depth with graham bensinger|the ringer from spotify"),
    ("Cooking Competitions", r"iron chef|hell'?s kitchen|chef vs chef|master ?chef|top chef|kitchen battles|"
                             r"great british (baking|menu)|come dine with me"),
    ("Celebrity Chefs", r"bobby flay|emeril lagasse|jamie oliver|rachael ray|martha stewart|lidia's kitchen|"
                        r"chef champion|chef roc show|kitchen nightmares|majordomo tv"),
    ("Food Travel", r"bizarre foods|bizzare foods|k-food & travel|travel & food|no reservations|tastemade travel"),
    ("Recipes & Techniques", r"test kitchen|cook's country|home cooking|cooking panda|bon app.tit|buzzfeed (food|tasty)|"
                             r"delicious eats|recipe\.tv|saturday kitchen|in the kitchen|new k food|"
                             r"^(bbc food|pbs food|pluto tv food|xumo free food tv|gusto( tv)?|tasty|tastemade|plated|hungry)$"),
    ("DIY & Gardening", r"family handyman|@home diy|craftsy|5-minute crafts|diy art|gardening|garden rescue|"
                       r"bbc home & garden|the repair shop|thesorrygirls"),
    ("Antiques & Collectibles", r"antiques road|american pickers|pawn stars|hardcore pawn|storage wars|cash in the attic"),
    ("Renovation & Real Estate", r"house nation|this old house|home crashers|my first place|homes under|million dollar (listing|dream home)|"
                                 r"chip & jo|property brothers|property & reno|income property|fixers and flippers|reno (duo|rehab)|"
                                 r"flipping nation|curb appeal|today's homeowner|the design network|tastemade home"),
]]

# Checked first for every channel (except cams and local): names that are clear whatever the source group.
OVERRIDES = [(c, rx(w)) for c, w in [
    ("BBQ & Smoking", r"\b(tastemade smokehouse|bbq|barbe[qc]ue|pitmasters?|grilling|mad dog and merrill)\b"),
    ("Fireplaces", r"fireplace|yule ?log|campfire|bonfire"),   # Dan: every fire channel in one place, holiday ones too
    # Dan: club and festival music plus fashion ("edgy is ok, nothing explicit"); teen profiles don't get this category.
    ("Nightlife", r"fashion ?tv|^ftv\b|global fashion|clubbing|^dance ?tv|^dance television|deluxe (dance|lounge)|"
                  r"number 1 dance|festival tv|ibiza"),
    ("Zen", r"^drone tv|^alps live"),
    ("Travel & Outdoors", r"horse & country"),
    ("Shows: Drama", r"^vuewho$"),   # its name must not say "micro drama": Roku 4.8 gives those a category and Home tile
    # Dan: international English news in its own folder (scripts/world_news.py adds the official feeds)
    ("World News", r"^(al jazeera|dw( english)?$|euronews (english|live|world)|france ?24( english| fast)?( \\(.*\\))?$|sky news|bbc news|nhk world|cgtn$|trt world|"
                   r"wion$|i24 ?news english|africanews|arirang tv|cna \(|cna international|abc news australia)"),
    ("Shows: Comedy", r"adult swim|wild 'n out"),
    ("Shows: Drama", r"^wildfire|designated survivor"),
    ("Tech & Science", r"(?<!fin)tech(?!no)|\bAI\b|computer|robot wars|esports|innovation|science(?! theater)|startalk|"
                       r"quantum makers|mark rober|mythbusters|modern marvels|nasa|popular science|^ted$|smithsonian|"
                       r"digital studios|magellantv now|inwonder|^wonder$|how to$"),
    ("Shows: Crime & Mystery", r"court tv|dateline|deadly women|fbi files|law & crime|on the case|sensing murder|"
                               r"britbox mysteries|^crime 360|trublu crime|in the heat of the night"),
    ("Shows: Horror & Paranormal", r"paranormal"),
    ("Shows: Sci-Fi & Fantasy", r"stargate|^xena"),
    ("Shows: Reality", r"teen mom|ink master|highway thru hell"),
    ("Movies", r"movie hub|popcorn central|soul flix|universal westerns"),
    ("Cars & Motors", r"^cars$|carwow|hagerty|^donut$|powernation|turbo|^rev'?n"),
    ("Sports", r"\bwwe\b|\baew\b|\bufc\b"),
    ("Music", r"billboard|\bvevo\b"),
    ("Shows: Reality", r"catfish"),
    ("Nature & Animals", r"akc tv|pet collective|dog whisperer|love nature|bbc earth|wildearth|wildest|"
                         r"naturescape|nat geo (wild|animals)|brave wilderness|lucky dog|love pets|rovr pets|"
                         r"dr\. pol|jack hanna|yorkshire vet|^wild nature|nature moments|inwild"),
    ("Zen", r"zenlife|^placid|^myzen|\byoga\b|meditat|mindful"),
    ("Documentary & History", r"classic arts"),
    ("World TV", r"tortues|zee one|sony kal|nolly africa|ondemand (china|korea)|arirang|running man|weekly idol|ygtv"),
    ("Sports", r"dazn|bundesliga|dfb play|ligue 1|real madrid|manchester city|football|golf|squash|tennis|lacrosse|"
               r"racing|rally|poker|wrestling|pac[- ]?12|\btsn\b|sportsgrid|team usa|fifa|billiard|^si tv|mtrspt|elevn"),
    ("News", r"al jazeera|^dw$|france 24|reuters|newsmax|^oan$|gb news|^gbn|sky news|global news national|scripps news|"
             r"mtn news|leadstory|radio-canada"),
    ("Kids & Family", r"^arthur$|barbie|masha|max & ruby|maya the bee|pocoyo|robocar|super wings|^tayo$|tobot|smurfs|"
                      r"kongsuni|cocobi|ketchup (girl|junior)|h2o & friends|he-man|supertoons|tiny pop|^pop( up)?$|"
                      r"dennis and gnasher|beano|teen vee|video game heroes"),
    ("Shows: Comedy", r"king of queens|sister sister|rules of engagement|8 out of 10|^taxi$|threes company|red green|"
                      r"corner gas|trevor noah|mr bean|ladbible|jamie vardy|peter crouch|therapy crouch"),
    ("Shows: Game Shows & Talk", r"tipping point|the chase|pointless|the cube|millionaire|american idol|the voice|"
                                 r"biggest loser|dragons den|ellen channel|chatshow|diary of a ceo"),
    ("Shows: Crime & Mystery", r"private eyes|rookie blue|ironside|flashpoint|hawaii five|born to kill|introuble|"
                               r"i almost got away|mob tv"),
    ("Shows: Sci-Fi & Fantasy", r"outer limits|bionic woman|incredible hulk|earth: final|hercules|defiance"),
    ("Shows: Westerns", r"wyatt earp|^lonestar$|red rock"),
    ("Shows: Drama", r"^suits$|poldark|all my children|7th heaven|nashville|curzon|^emotional$|tribeca|amc cupid"),
    ("Shows: Reality", r"geordie|keeping up|tattoo fixers|compulsive cleaners|graveyard carz|deadliest roads|"
                       r"emergency|^real life|so\.\.\.?real|u&real heroes|a new life in the sun|trucking hell|"
                       r"real heroes|all real|ctv gets real|ctv gridlock"),
    ("Music", r"xite|^now \d0s|that's \d0|qwest|metal\.rocks|fuse beat|revolt|vivaldi|sky mix|artist of the year"),
    ("Nature & Animals", r"sharkfest|earth touch|waterbear|monkey rescue"),
    ("Documentary & History", r"world war|^timeline|mysterious worlds|u&the past|u&transport|icons unearthed|"
                              r"curiousity now|sky arts"),
    ("Food & Home", r"garden rescue|great british menu|dinner date|cash in the attic|fixers and flippers|gusto|"
                    r"5-minute crafts|skillshare|smart healthy|infast lifestyle"),
    ("Travel & Outdoors", r"no reservations|timber kings|waypoint|inside outside"),
    ("Cars & Motors", r"mav tv"),
    # Names that used to land in "More channels" (2026-12-24 check).
    ("Zen", r"time2rlx"),
    ("Sports", r"\bf1 channel|motogp|dp world tour|^wpt$|strongman|swac tv|fantasy life|german soccer|womensports|"
               r"skate ?boarding|snow ?boarder"),
    ("Kids & Family", r"beyblade|toony planet|pbs kids|dreamworks channel"),
    ("Music", r"stingray (\d0s|2000s|nothing but|pop adult)|tiktok radio|playing for change"),
    ("Shows: Game Shows & Talk", r"cash cab|shark tank|taskmaster|trivia"),
    ("Shows: Drama", r"the good doctor|white collar|nypd blue|the shield|rescue me"),
    ("Shows: Horror & Paranormal", r"the dead files|dark side of"),
    ("Food & Home", r"bobby flay|martha stewart|curb appeal|design network|nesting tv|my first place|majordomo"),
    ("News", r"the hill tv|don lemon|^newsworld$|one america news"),
    ("Movies", r"john wick|lionsgate|trailers from hell"),
    ("Documentary & History", r"docsville|cna originals"),
]]
# In the kids groups, channels that aren't for kids.
NOT_KIDS = rx(r"fox soul|flowers tv|positiv|\bebs\b|free stuff|red apple|uctv|team liquid|amg tv|nyxt|mcn6|"
              r"bizaar|olelo|^pbs$")

# Groups whose name already says what's in them.
DIRECT = {
    "News": "News", "Business & Markets": "Business & Markets", "Weather": "Weather",
    "Sports": "Sports", "Movies": "Movies", "Music": "Music", "Kids": "Kids & Family",
    "Family": "Kids & Family", "Learning": "Kids & Family", "Food & Home": "Food & Home",
    "Documentary": "Documentary & History", "Documentary & Science": "Documentary & History", "Comedy": "Shows: Comedy", "Classic TV": "Shows: Classic TV",
    "Holiday": "Holiday", "Relax": "Zen", "Cars": "Cars & Motors",
    "Travel & Outdoors": "Travel & Outdoors", "Anime": "Kids & Family",
}
# Groups that get sorted by name keywords. Anything not matched lands in the fallback.
CATCH_ALL = {"Entertainment": "More channels", "TV Shows": "Shows: Drama", "General": "More channels",
             "30A TV": "Travel & Outdoors", "PBS": "Documentary & History", "Other": "More channels",
             "Undefined": "More channels", "More channels": "More channels", "Lifestyle": "Food & Home", "Series": "Shows: Drama",
             "Entertainment & Shows": "Shows: Drama", "Culture": "Documentary & History",
             "Science": "Documentary & History", "Animation": "Kids & Family", "Outdoor": "Travel & Outdoors",
             "Auto": "Cars & Motors", "Classic": "Shows: Classic TV"}

STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida",
    "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}
CITIES = {"los angeles": "CA", "san diego": "CA", "san francisco": "CA", "long beach": "CA",
    "santa monica": "CA", "buena park": "CA", "fountain valley": "CA", "gilroy": "CA", "whittier": "CA",
    "santa maria": "CA", "peninsula": "CA", "tampa": "FL", "miami": "FL", "fort myers": "FL",
    "fort lauderdale": "FL", "fort pierce": "FL", "pompano": "FL", "st. pete": "FL", "st johns": "FL",
    "st. johns": "FL", "port st lucie": "FL", "fernandina": "FL", "tallahassee": "FL", "martin county": "FL",
    "hillsborough": "FL", "west palm": "FL", "detroit": "MI", "battle creek": "MI", "monroe": "MI",
    "philadelphia": "PA", "phl": "PA", "dallas": "TX", "houston": "TX", "central texas": "TX",
    "washington dc": "DC", "dc.gov": "DC", "district of columbia": "DC", "denver": "CO", "omaha": "NE",
    "kansas city": "MO", "chicago": "IL", "champaign": "IL", "new orleans": "LA", "phoenix": "AZ",
    "phx": "AZ", "glendale 11 az": "AZ", "yuma": "AZ", "lake havasu": "AZ", "las vegas": "NV",
    "albuquerque": "NM", "baltimore": "MD", "delmarva": "DE", "natick": "MA", "bolton": "CT",
    "connecticut": "CT", "derry": "NH", "hastings-on-hudson": "NY", "white plains": "NY", "olelo": "HI", "ktvu": "CA", "kdfw": "TX", "wttg": "DC", "wtvt": "FL", "wtxf": "PA", "wofl": "FL", "waga": "GA", "wjbk": "MI", "kmsp": "MN", "kcpq": "WA", "wkbw": "NY", "wcpo": "OH", "katc": "LA", "koaa": "CO", "ksby": "CA", "lex 18": "KY", "7 abc denver": "CO", "2 news oklahoma": "OK", "kttv": "CA", "kvcr": "CA", "wbtv": "NC",
    "orange government": "FL", "san louis obispo": "CA", "boston": "MA", "atlanta": "GA", "seattle": "WA"}

CAM_KINDS = [
    ("Cams: Beaches", r"beach|seaside|shore|coast|pier|key west"),
    ("Cams: Harbors & Rivers", r"harbor|harbour|port |river|lock \d|bridge|cruise|marine|lighthouse"),
    ("Cams: Airports", r"airport|airstrip"),
    ("Cams: Trains", r"train|rail|station|treinstation"),
    ("Cams: Animals", r"aquarium|zoo|musk ox|eagle|bird|bear|animal"),
    ("Cams: Volcanoes", r"volcano|kilauea"),
    ("Cams: Space", r"nasa|space|iss\b"),
    ("Cams: Ski & Mountains", r"mount |mountain|ski|observatory|jackson hole|ruidoso|alpine"),
    ("Cams: Parks & Nature", r"park|nature|natuur|garden|wetland|yellowstone|cherry blossom|lake|pond|"
                             r"cabins"),
    ("Cams: Traffic", r"traffic|i-\d+|highway"),
    ("Cams: Weather", r"weather"),
]
CAM_KINDS = [(c, rx(w)) for c, w in CAM_KINDS]
# Sports channels by kind; the apps show them in one "Sports" folder. Networks that show everything stay in "Sports".
SPORT_KINDS = [
    ("Sports: Fighting & Wrestling", r"\bwwe\b|\baew\b|\btna\b|wrestl|\bufc\b|\bmma\b|bellator|\bpfl\b|boxing|kickbox|fight|grappl|"
                                     r"combat|lucha|top rank|golden boy|one championship|\bxfc\b|ringside|strongman"),
    ("Sports: Racing & Motors", r"\bf1\b|formula 1|motogp|nascar|nhra|racing|racer\b|rally|motor|speed sport|mtrspt|moto|"
                               r"monster jam|torque|powersports|rpm\b"),
    ("Sports: Soccer", r"soccer|fifa|golazo|goal tv|barça|barca|real madrid|manchester|ligue 1|uefa|football league|"
                       r"professional football|bundesliga|dfb"),
    ("Sports: Golf, Tennis & Pickleball", r"golf|pga|dp world tour|tennis|\bt2\b|padel|pickleball"),
    ("Sports: Action & Outdoor", r"x games|surf|skate|snow|\bski\b|slopes|red bull|gopro|adrenaline|xtrem|extreme|fuel tv|"
                                 r"bassmaster|fishing|game & fish|field & stream|meateater|shooting|outdoor|nautical|"
                                 r"ninja warrior|magnus midtbo|adventure"),
    ("Sports: Poker, Pool & Games", r"poker|\bwpt\b|triton|billiard|snooker|darts|bowling|cornhole|\bitsf\b"),
    ("Sports: Leagues & College", r"\bnfl\b|\bmlb\b|milb|\bnba\b|\bnhl\b|locked on|pac[- ]?12|\bacc\b|big 12|\bsec\b|hbcu|swac|"
                                  r"homerun|hoop|gfn football|hockey|chgo|nesn|\bmsg\b|phly|lacrosse|big ten|college"),
]
SPORT_KINDS = [(c, rx(w)) for c, w in SPORT_KINDS]
DUTCH = [(r"\btreinstation\b", "train station"), (r"\bnatuur\b", "nature"), (r"\bstraat\b", "street"),
         (r"noordwest zicht", "northwest view"), (r"zuidwest zicht", "southwest view"), (r"\bvanaf\b", "from"),
         (r" ?\(Vrijheidsbeeld\)", ""), (r"\bsloop\b", "view"), (r"^cam (\d)\)$", r"Las Vegas cam \1")]

def state_of(name):
    low = name.lower()
    for city, st in CITIES.items():
        if city in low:
            return STATES[st]
    m = re.search(r"(?:\s|\()([A-Z]{2})(?:\)|\s*$|\s*\()", name)
    if m and m.group(1) in STATES:
        return STATES[m.group(1)]
    return None

LOCAL_HINT = rx(r"^(ABC|CBS|NBC|FOX|PBS|CW)\s?\d|\b[KW][A-Z]{2,3}(-?(TV|DT|LD|CD))?\b.*\b\d+(\.\d)?\b|"
                r"olelo|ktvu|kdfw|wttg|wtvt|wtxf|wofl|waga|wjbk|kmsp|kcpq|wkbw|wcpo|katc|koaa|ksby|lex 18|7 abc|2 news|kttv|kvcr|wbtv|council|government|city tv|community|council|county|access|meeting|channel \d+$|gov ?tv|\bctv\b")

# Feed labels some lists add to names ("Geo", "alt", "Alt 2") and country tags of foreign feeds.
# Dan's home area (Jacksonville, FL): its stations, Local Now Jacksonville and nearby cams get their own "Jax" category.
JAX = re.compile(r"jacksonville|\bjax\b|\bwjxt|\bwtlv|\bwjxx|\bwjax|\bwfox|\bwtev|\bwjct|\bwcwj|first coast|news4jax|st\.? augustine|fernandina|ponte vedra|vilano|amelia island|atlantic beach|neptune beach|mayport|orange park", re.I)
JAX_NOT = re.compile(r"jacksontn|\bPBS \(WJXT\)", re.I)   # Local Now Jackson, TN; a mislabeled PBS feed
# Relays through someone else's proxy or a home server, not the channel's own feed.
BAD_HOST = re.compile(r"proxy\d*\.php|duckdns\.org|\.cfd/", re.I)
NAME_JUNK = re.compile(r"\s+(?:Geo|alt|Alt \d+|other|wrong c)\b", re.I)
FOREIGN = re.compile(r"\((?:AR|AT|BE|BR|CH|CL|CO|DE|DK|ES|FR|IE|IN|IT|MX|SE|NL|PT|NO|FI|PL|JP|KR|ID|PE|EC|VE|GT|TR)\)|"
                     r"\b(?:portuguese|brazil|brasil|portugu[eê]s|deutsch|italiano|fran[cç]ais|hindi|korean to id)\b", re.I)
LOCALNOW = re.compile(r"^LocalNow - ", re.I)
CANADA_LOCAL = re.compile(r"^(CBC News|Global News|CTV News|CBC Ottawa)\b(?! National)", re.I)

STATE_CODE = {"Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
          "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC", "Washington DC": "DC", "Florida": "FL",
          "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA",
          "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
          "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
          "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
          "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
          "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD",
          "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
          "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY", "Puerto Rico": "PR", "Guam": "GU",
          "Virgin Islands": "VI"}
LOCAL_TAG = dict(STATE_CODE, **{"Canada": "Canada"})

def clean_name(name):
    old = None
    while old != name:
        old, name = name, NAME_JUNK.sub("", name).strip()
    return name

def classify(name, group):
    if group.startswith("Cams: "):
        if DROP_CAMS.search(name):
            return None
        kind = group[6:]
        if kind in ("USA",) or not any(c == group for c, _ in CAM_KINDS) and kind not in (
                "Cities & Landmarks", "Construction", "Sports", "Underwater"):
            for cat, r in CAM_KINDS:
                if r.search(name):
                    return cat
            return "Cams: Cities & Landmarks"
        return group
    if group.startswith("Local: "):
        return group
    if group == "My channels":
        return group
    if name.startswith("WBTV: "):        # Warner Bros. TV channels, not the Charlotte station
        return classify(name[6:], "TV Shows")
    if DROP.search(name) or FOREIGN.search(name) or PAID.match(name):
        return None
    if LOCALNOW.search(name):
        return "Local: Local Now cities"
    if CANADA_LOCAL.search(name):
        return "Local: Canada"
    if SPANISH.search(name):
        return "En Español"
    if group in ("Local News", "Local & Community") or (group in CATCH_ALL and LOCAL_HINT.search(name)):
        st = state_of(name)
        if st:
            return "Local: " + st
        if group in ("Local News", "Local & Community"):
            return "Local: Community TV"
    for cat, r in OVERRIDES:
        if r.search(name):
            return cat
    if group in ("Kids", "Family", "Learning") and NOT_KIDS.search(name):
        return "More channels"
    if group in DIRECT:
        # A few names are clearer than their source's group (e.g. a holiday movie channel).
        for cat, r in NAME_RULES[:2]:
            if r.search(name):
                return cat
        return DIRECT[group]
    for cat, r in NAME_RULES:
        if r.search(name):
            return cat
    return CATCH_ALL.get(group, group)

def main(src, dst):
    lines = open(src, encoding="utf-8").read().splitlines()
    out, entries, counts, i = [], [], {}, 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXTINF") and i + 1 < len(lines):
            url = lines[i + 1]
            m = re.search(r'group-title="([^"]*)"', line)
            group = m.group(1) if m else "Other"
            raw = line.rsplit('",', 1)[-1] if '",' in line else line.split(",", 1)[-1]
            name = clean_name(raw.strip())
            if name != raw:
                line = line[: len(line) - len(raw)] + name
            cat = None if BAD_HOST.search(url) else classify(name, group)
            i += 2
            if cat is not None and JAX.search(name) and not JAX_NOT.search(name + " " + url):
                cat = "Jax"
            if cat is None:
                continue
            if cat == "Food & Home":
                cat = next((c for c, r in FOOD_AND_HOME if r.search(name)), cat)
            if cat == "Sports":
                cat = next((c for c, r in SPORT_KINDS if r.search(name)), cat)
            sub = ""
            if cat.startswith("Local: "):
                # Dan: one "Local" category instead of a menu entry per state. The state goes on the name.
                sub = cat[7:]
                tag = LOCAL_TAG.get(sub, "")
                if tag and not re.search(r"\b%s\b" % re.escape(tag), name):
                    line = line + " · " + tag
                cat = "Local"
            if cat == "Local" and (sub == "Florida" or re.search(r"\bFL$|^LocalNow - (Miami|Orlando|Tampa)$|^Very (Orlando|South Florida) by ", name, re.I)):
                cat = "Florida"
            if cat in ("News", "Weather") and re.search(r"^(FOX LOCAL (Orlando|Tampa Bay)|NBC 6 South Florida News|WFTV Orlando)$", name, re.I):
                cat = "Florida"
            if cat.startswith("Cams: "):
                new = name
                for a, b in DUTCH:
                    new = re.sub(a, b, new, flags=re.I)
                if new != name:
                    line = line[: len(line) - len(name)] + new
            if m:
                line = line.replace(m.group(0), 'group-title="%s"' % cat.replace('"', ""), 1)
            else:
                line = line.replace("#EXTINF:-1", '#EXTINF:-1 group-title="%s"' % cat, 1)
            entries.append((cat, sub, line, url))
            counts[cat] = counts.get(cat, 0) + 1
        else:
            if not line.startswith("#EXTINF"):
                out.append(line)
            i += 1
    # Grouped and in A-Z order of category, so sub-groups inside a folder (Beaches, Trains...) list A-Z.
    # Local channels list by state, then as they came.
    for cat, sub, line, url in sorted(entries, key=lambda e: (e[0].lower(), e[1] in ("Community TV", "Local Now cities", "Canada"), e[1])):
        out += [line, url]
    open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1]):
        print("%5d  %s" % (v, k))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

import re, ipaddress, urllib.parse as up
# Hosts that restream other broadcasters' channels or are otherwise not the rights holder.
BAD_HOSTS = ["aynaott.com","aynascope.net","smartplaytv.in","tvzamora.com","iptvperu.tv","freem3u.xyz",
  "tvnow247.today","botflix.tv","whiplash.cc","cclouds.in","ddns.net",".com.br","onnethn.com","giatvcdn.com",
  "omxx.net","edgenextcdn.net","skygo.mn","warnermediacdn.com","nowtelly.com","cammonitorplus.net"]
# Paid cable/premium networks: any free stream of these is very likely unauthorized, so skip them by name.
PAID = re.compile(r"^(CNN|CNN International.*|CNBC.*|MSNBC|Fox News( Channel)?|Fox Business( Network)?|ESPN( ?\d| News|U)?|ESPN Deportes|"
  r"TBS.*|TNT.*|TCM.*|truTV.*|Cartoon Network.*|HBO.*|Cinemax.*|Showtime.*|Starz.*|AMC|FX|FXX|USA Network|Bravo|E!|"
  r"Disney( Channel| Junior| XD)?|Nickelodeon|Nick Jr\.?|Discovery( Channel)?|TLC|HGTV|Food Network|History|A&E|Lifetime|"
  r"NFL Network|NBA TV|NHL Network|Golf Channel|Fox Sports.*|FS1|FS2|Big Ten Network|SEC Network|ACC Network)$", re.I)

def bad_host(url):
    h = (up.urlparse(url).hostname or "").lower()
    try: ipaddress.ip_address(h); return True
    except ValueError: pass
    return any(h.endswith(b) or b in h for b in BAD_HOSTS)

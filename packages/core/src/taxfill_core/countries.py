"""Names of countries, to tell a country from any other words on a filed return (``read_return``). A closed list: what is
not here is not a country. Names only; the web's own table has the codes."""
from __future__ import annotations

import re
import unicodedata

__all__ = ["is_countries"]

# ISO 3166-1, in short English names.
_NAMES = (
    "Afghanistan|Aland Islands|Albania|Algeria|American Samoa|Andorra|Angola|Anguilla|Antarctica|"
    "Antigua and Barbuda|Argentina|Armenia|Aruba|Australia|Austria|Azerbaijan|Bahamas|Bahrain|Bangladesh|"
    "Barbados|Belarus|Belgium|Belize|Benin|Bermuda|Bhutan|Bolivia|Bosnia and Herzegovina|Botswana|"
    "Bouvet Island|Brazil|British Indian Ocean Territory|British Virgin Islands|Brunei|Bulgaria|Burkina Faso|"
    "Burundi|Cambodia|Cameroon|Canada|Cape Verde|Caribbean Netherlands|Cayman Islands|"
    "Central African Republic|Chad|Chile|China|Christmas Island|Cocos (Keeling) Islands|Colombia|Comoros|"
    "Cook Islands|Costa Rica|Cote d'Ivoire|Croatia|Cuba|Curacao|Cyprus|Czechia|"
    "Democratic Republic of the Congo|Denmark|Djibouti|Dominica|Dominican Republic|East Timor|Ecuador|Egypt|"
    "El Salvador|Equatorial Guinea|Eritrea|Estonia|Eswatini|Ethiopia|Falkland Islands|Faroe Islands|Fiji|"
    "Finland|France|French Guiana|French Polynesia|French S. Terr.|Gabon|Gambia|Georgia|Germany|Ghana|"
    "Gibraltar|Greece|Greenland|Grenada|Guadeloupe|Guam|Guatemala|Guernsey|Guinea|Guinea-Bissau|Guyana|"
    "Haiti|Heard Island and McDonald Islands|Honduras|Hong Kong|Hungary|Iceland|India|Indonesia|Iran|Iraq|"
    "Ireland|Isle of Man|Israel|Italy|Jamaica|Japan|Jersey|Jordan|Kazakhstan|Kenya|Kiribati|Kuwait|"
    "Kyrgyzstan|Laos|Latvia|Lebanon|Lesotho|Liberia|Libya|Liechtenstein|Lithuania|Luxembourg|Macau|"
    "Madagascar|Malawi|Malaysia|Maldives|Mali|Malta|Marshall Islands|Martinique|Mauritania|Mauritius|"
    "Mayotte|Mexico|Micronesia|Moldova|Monaco|Mongolia|Montenegro|Montserrat|Morocco|Mozambique|Myanmar|"
    "Namibia|Nauru|Nepal|Netherlands|New Caledonia|New Zealand|Nicaragua|Niger|Nigeria|Niue|Norfolk Island|"
    "North Korea|North Macedonia|Northern Mariana Islands|Norway|Oman|Pakistan|Palau|Palestine|Panama|"
    "Papua New Guinea|Paraguay|Peru|Philippines|Pitcairn Islands|Poland|Portugal|Puerto Rico|Qatar|"
    "Republic of the Congo|Reunion|Romania|Russia|Rwanda|Saint Barthelemy|Saint Helena|Saint Kitts and Nevis|"
    "Saint Lucia|Saint Martin|Saint Pierre and Miquelon|Saint Vincent and the Grenadines|Samoa|San Marino|"
    "Sao Tome and Principe|Saudi Arabia|Senegal|Serbia|Seychelles|Sierra Leone|Singapore|Sint Maarten|"
    "Slovakia|Slovenia|Solomon Islands|Somalia|South Africa|South Georgia and the South Sandwich Islands|"
    "South Korea|South Sudan|Spain|Sri Lanka|Sudan|Suriname|Svalbard and Jan Mayen|Sweden|Switzerland|Syria|"
    "Taiwan|Tajikistan|Tanzania|Thailand|Togo|Tokelau|Tonga|Trinidad and Tobago|Tunisia|Turkey|"
    "Turkmenistan|Turks and Caicos Is|Turks and Caicos Islands|Tuvalu|U.S. Virgin Islands|"
    "US minor outlying islands|Uganda|Ukraine|United Arab Emirates|United Kingdom|United States|Uruguay|"
    "Uzbekistan|Vanuatu|Vatican City|Venezuela|Vietnam|Virgin Islands (UK)|Virgin Islands (US)|"
    "Wallis and Futuna|Western Sahara|Yemen|Zambia|Zimbabwe"
)
# Other ways people write them.
_ALSO = (
    "USA|US|United States of America|America|UK|Great Britain|England|Scotland|Wales|Northern Ireland|PRC|"
    "PR China|People's Republic of China|Peoples Republic of China|China PRC|Mainland China|Hong Kong SAR|"
    "Macao|Macau SAR|Korea|Republic of Korea|Korea South|Korea Republic of|ROK|"
    "Democratic People's Republic of Korea|Korea North|Republic of China|Taiwan ROC|Viet Nam|Russian Federation|"
    "Czech Republic|Turkiye|Türkiye|Burma|Ivory Coast|Côte d'Ivoire|Swaziland|Macedonia|Holland|"
    "The Netherlands|The Bahamas|The Gambia|The Philippines|Republic of the Philippines|Republic of India|"
    "Islamic Republic of Iran|Iran Islamic Republic of|Syrian Arab Republic|Cabo Verde|Timor-Leste|Congo|"
    "Congo Kinshasa|Congo Brazzaville|DR Congo|DRC|Kosovo|Federated States of Micronesia|Republic of Moldova|"
    "Tanzania United Republic of|United Republic of Tanzania|Bolivarian Republic of Venezuela|Brasil|Deutschland|"
    "España|UAE|Kingdom of Saudi Arabia|KSA|Brunei Darussalam|Lao PDR|Slovak Republic|Holy See|Curaçao|"
    "Réunion|São Tomé and Príncipe|Trinidad|St Lucia|St Kitts and Nevis|St Vincent and the Grenadines|"
    "Republic of Ireland|Federal Republic of Germany|Federative Republic of Brazil|United Mexican States"
)


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^a-z]", "", "".join(c for c in plain if not unicodedata.combining(c)).casefold())


_KNOWN = frozenset(_fold(name) for name in f"{_NAMES}|{_ALSO}".split("|"))


def is_countries(text: str) -> bool:
    """One country, or several with a comma, a semicolon, "/", "&" or "and" between them."""
    if re.search(r"[0-9]", text):
        return False
    return _fold(text) in _KNOWN or all(_fold(part) in _KNOWN for part in re.split(r"[,;/&]| and ", text, flags=re.I))

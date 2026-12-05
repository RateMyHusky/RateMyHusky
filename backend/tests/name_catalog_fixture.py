"""A small catalog for the name resolver's tests: people who share surnames, first names
and whole names, a suffix, a middle name, an approved nickname, and courses whose titles
contain each other."""
from rag.name_catalog import build_catalog

PROFESSORS = [
    {"slug": "olin-guha", "name": "Olin Guha", "name_key": "olin guha", "department": "Khoury",
     "total_reviews": 30},
    {"slug": "ann-lee", "name": "Ann Lee", "name_key": "ann lee", "department": "Math"},
    {"slug": "jung-lee", "name": "Jung Lee", "name_key": "jung lee", "department": "Khoury"},
    {"slug": "stavros-tripakis", "name": "Stavros Tripakis", "name_key": "stavros tripakis",
     "department": "Khoury", "total_reviews": 12},
    {"slug": "christopher-wilson", "name": "Christopher Wilson",
     "name_key": "christopher wilson", "department": "Khoury"},
    {"slug": "charles-cox-iii", "name": "Charles Cox III", "name_key": "charles cox iii"},
    {"slug": "hanna-kim", "name": "Hanna Kim", "name_key": "hanna kim", "department": "Math",
     "total_reviews": 12},
    {"slug": "will-smith", "name": "Will Smith", "name_key": "will smith"},
    {"slug": "ann-smith", "name": "Ann Smith", "name_key": "ann smith"},
    {"slug": "michael-power", "name": "Michael Power", "name_key": "michael j power",
     "department": "Business", "total_reviews": 9},
    {"slug": "michael-power-2", "name": "Michael Power", "name_key": "michael power",
     "department": "Business", "total_reviews": 4},
    {"slug": "kevin-gold", "name": "Kevin Gold", "name_key": "kevin gold", "department": "Khoury"},
    {"slug": "natalia-gold", "name": "Natalia Gold", "name_key": "natalia gold",
     "department": "Math"},
    {"slug": "akshar-varma", "name": "Akshar Varma", "name_key": "akshar varma"},
    {"slug": "elena-strange", "name": "Elena Strange", "name_key": "elena strange"},
    {"slug": "silvio-amir-alves-moreira", "name": "Silvio Amir",
     "name_key": "silvio amir alves moreira"},
    {"slug": "ellen-page", "name": "Ellen Page", "name_key": "ellen page"},
    {"slug": "rajagopal-venkatesaramani", "name": "Rajagopal Venkatesaramani",
     "name_key": "rajagopal venkatesaramani"},
    {"slug": "arpit-raj", "name": "Arpit Raj", "name_key": "arpit raj"},
    {"slug": "max-white", "name": "Max White", "name_key": "max white"},
    {"slug": "judith-hall", "name": "Judith Hall", "name_key": "judith hall"},
    {"slug": "maria-alves-costa", "name": "Maria Costa", "name_key": "maria alves costa"},
    {"slug": "richard-west", "name": "Richard West", "name_key": "richard west"},
    {"slug": "suzanne-richard", "name": "Suzanne Richard", "name_key": "suzanne richard"},
]
COURSES = [
    {"code": "CS 3500", "name": "Object-Oriented Design"},
    {"code": "CS3000", "name": "Algorithms and Data"},
    {"code": "DS 2000", "name": "Data Science"},
    {"code": "DS3000", "name": "Foundations of Data Science"},
    {"code": "CS1800", "name": "Discrete Structures"},
    {"code": "CS5002", "name": "Discrete Structures"},
]
# An approved nickname as review_agent writes it: one first-name word.
ALIASES = [{"alias_key": "laney", "slug": "elena-strange"}]

CAT = build_catalog(PROFESSORS, COURSES, ALIASES, {})

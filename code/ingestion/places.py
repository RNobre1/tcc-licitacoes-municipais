"""Places that the price search can be limited to: Brazil's regions, states and parts of Pará.

The regions inside a state are the intermediate geographic regions of IBGE (2017), read on
2026-12-30 from https://servicodados.ibge.gov.br/api/v1/localidades/municipios. Only Pará has
them, because it is the state of the municipality that uses the system.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

STATE_NAMES: Mapping[str, str] = {
    "AC": "Acre",
    "AL": "Alagoas",
    "AM": "Amazonas",
    "AP": "Amapá",
    "BA": "Bahia",
    "CE": "Ceará",
    "DF": "Distrito Federal",
    "ES": "Espírito Santo",
    "GO": "Goiás",
    "MA": "Maranhão",
    "MG": "Minas Gerais",
    "MS": "Mato Grosso do Sul",
    "MT": "Mato Grosso",
    "PA": "Pará",
    "PB": "Paraíba",
    "PE": "Pernambuco",
    "PI": "Piauí",
    "PR": "Paraná",
    "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte",
    "RO": "Rondônia",
    "RR": "Roraima",
    "RS": "Rio Grande do Sul",
    "SC": "Santa Catarina",
    "SE": "Sergipe",
    "SP": "São Paulo",
    "TO": "Tocantins",
}

COUNTRY_REGIONS: Mapping[str, tuple[str, ...]] = {
    "Norte": ("AC", "AM", "AP", "PA", "RO", "RR", "TO"),
    "Nordeste": ("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"),
    "Centro-Oeste": ("DF", "GO", "MS", "MT"),
    "Sudeste": ("ES", "MG", "RJ", "SP"),
    "Sul": ("PR", "RS", "SC"),
}

# The state that is divided further, and its municipalities by intermediate region.
HOME_STATE = "PA"
HOME_REGIONS: Mapping[str, Mapping[int, str]] = {
    "Santarém": {
        1500404: "Alenquer",
        1501006: "Aveiro",
        1501451: "Belterra",
        1502855: "Curuá",
        1503002: "Faro",
        1503606: "Itaituba",
        1503754: "Jacareacanga",
        1503903: "Juruti",
        1504752: "Mojuí dos Campos",
        1504802: "Monte Alegre",
        1505031: "Novo Progresso",
        1505106: "Óbidos",
        1505304: "Oriximiná",
        1505650: "Placas",
        1506005: "Prainha",
        1506195: "Rurópolis",
        1506807: "Santarém",
        1507979: "Terra Santa",
        1508050: "Trairão",
    },
    "Altamira": {
        1500503: "Almeirim",
        1500602: "Altamira",
        1500859: "Anapu",
        1501725: "Brasil Novo",
        1504455: "Medicilândia",
        1505908: "Porto de Moz",
        1507805: "Senador José Porfírio",
        1508159: "Uruará",
        1508357: "Vitória do Xingu",
    },
    "Belém": {
        1500107: "Abaetetuba",
        1500206: "Acará",
        1500800: "Ananindeua",
        1501303: "Barcarena",
        1501402: "Belém",
        1501501: "Benevides",
        1501907: "Bujaru",
        1502103: "Cametá",
        1502608: "Colares",
        1502756: "Concórdia do Pará",
        1503309: "Igarapé-Miri",
        1504000: "Limoeiro do Ajuru",
        1504422: "Marituba",
        1504604: "Mocajuba",
        1504703: "Moju",
        1505205: "Oeiras do Pará",
        1506351: "Santa Bárbara do Pará",
        1506500: "Santa Izabel do Pará",
        1507003: "Santo Antônio do Tauá",
        1507102: "São Caetano de Odivelas",
        1507953: "Tailândia",
        1508001: "Tomé-Açu",
        1508209: "Vigia",
    },
    "Breves": {
        1500305: "Afuá",
        1500701: "Anajás",
        1501105: "Bagre",
        1501808: "Breves",
        1502004: "Cachoeira do Arari",
        1502509: "Chaves",
        1502806: "Curralinho",
        1503101: "Gurupá",
        1504505: "Melgaço",
        1504901: "Muaná",
        1505700: "Ponta de Pedras",
        1505809: "Portel",
        1506302: "Salvaterra",
        1506401: "Santa Cruz do Arari",
        1507706: "São Sebastião da Boa Vista",
        1507904: "Soure",
    },
    "Castanhal": {
        1500909: "Augusto Corrêa",
        1500958: "Aurora do Pará",
        1501600: "Bonito",
        1501709: "Bragança",
        1501956: "Cachoeira do Piriá",
        1502202: "Capanema",
        1502301: "Capitão Poço",
        1502400: "Castanhal",
        1502905: "Curuçá",
        1502939: "Dom Eliseu",
        1503077: "Garrafão do Norte",
        1503200: "Igarapé-Açu",
        1503408: "Inhangapi",
        1503457: "Ipixuna do Pará",
        1503507: "Irituia",
        1504059: "Mãe do Rio",
        1504109: "Magalhães Barata",
        1504307: "Maracanã",
        1504406: "Marapanim",
        1504950: "Nova Esperança do Piriá",
        1505007: "Nova Timboteua",
        1505403: "Ourém",
        1505502: "Paragominas",
        1505601: "Peixe-Boi",
        1506104: "Primavera",
        1506112: "Quatipuru",
        1506203: "Salinópolis",
        1506559: "Santa Luzia do Pará",
        1506609: "Santa Maria do Pará",
        1506906: "Santarém Novo",
        1507201: "São Domingos do Capim",
        1507409: "São Francisco do Pará",
        1507466: "São João da Ponta",
        1507474: "São João de Pirabas",
        1507607: "São Miguel do Guamá",
        1507961: "Terra Alta",
        1508035: "Tracuateua",
        1508126: "Ulianópolis",
        1508308: "Viseu",
    },
    "Marabá": {
        1500131: "Abel Figueiredo",
        1501204: "Baião",
        1501576: "Bom Jesus do Tocantins",
        1501758: "Brejo Grande do Araguaia",
        1501782: "Breu Branco",
        1502152: "Canaã dos Carajás",
        1502772: "Curionópolis",
        1502954: "Eldorado do Carajás",
        1503093: "Goianésia do Pará",
        1503705: "Itupiranga",
        1503804: "Jacundá",
        1504208: "Marabá",
        1504976: "Nova Ipixuna",
        1505064: "Novo Repartimento",
        1505486: "Pacajá",
        1505494: "Palestina do Pará",
        1505536: "Parauapebas",
        1505635: "Piçarra",
        1506187: "Rondon do Pará",
        1507151: "São Domingos do Araguaia",
        1507458: "São Geraldo do Araguaia",
        1507508: "São João do Araguaia",
        1508100: "Tucuruí",
    },
    "Redenção": {
        1500347: "Água Azul do Norte",
        1501253: "Bannach",
        1502707: "Conceição do Araguaia",
        1502764: "Cumaru do Norte",
        1503044: "Floresta do Araguaia",
        1505437: "Ourilândia do Norte",
        1505551: "Pau D'Arco",
        1506138: "Redenção",
        1506161: "Rio Maria",
        1506583: "Santa Maria das Barreiras",
        1506708: "Santana do Araguaia",
        1507300: "São Félix do Xingu",
        1507755: "Sapucaia",
        1508084: "Tucumã",
        1508407: "Xinguara",
    },
}
# What people of the region call the west of the state: the regions of Santarém and Altamira.
WEST_REGIONS = ("Santarém", "Altamira")


@dataclass(frozen=True)
class Place:
    """One choice of the place filter. `municipality_codes` is empty when whole states count."""

    key: str
    label: str
    states: tuple[str, ...]
    municipality_codes: frozenset[int] = frozenset()


def _home_place(key: str, label: str, regions: tuple[str, ...]) -> Place:
    codes = frozenset(code for region in regions for code in HOME_REGIONS[region])
    return Place(key, label, (HOME_STATE,), codes)


def _slug(name: str) -> str:
    return name.lower().replace(" ", "-").translate(str.maketrans("áãçéíóô", "aaceioo"))


# In the order of the screen: near first.
PLACE_GROUPS: tuple[tuple[str, tuple[Place, ...]], ...] = (
    (
        STATE_NAMES[HOME_STATE],
        (
            Place(HOME_STATE.lower(), f"{STATE_NAMES[HOME_STATE]}, o estado todo", (HOME_STATE,)),
            _home_place("pa-oeste", "Oeste do Pará (Santarém e Altamira)", WEST_REGIONS),
            *(
                _home_place(f"pa-{_slug(region)}", f"Região de {region}", (region,))
                for region in HOME_REGIONS
            ),
        ),
    ),
    (
        "Regiões do Brasil",
        tuple(
            Place(f"regiao-{_slug(region)}", region, states)
            for region, states in COUNTRY_REGIONS.items()
        ),
    ),
    (
        "Outros estados",
        tuple(
            Place(code.lower(), name, (code,))
            for code, name in sorted(STATE_NAMES.items(), key=lambda pair: _slug(pair[1]))
            if code != HOME_STATE
        ),
    ),
)
PLACES: Mapping[str, Place] = {place.key: place for _, places in PLACE_GROUPS for place in places}

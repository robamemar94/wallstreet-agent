"""
Distribución de la cartera (vista «Distribución» de Mi Portfolio): por activo, rol, divisa, sector y país, más unas
cifras de concentración. Lo que pesa menos de MIN_PCT se agrupa en «Otros» para que los roscos se puedan leer.
"""
from typing import Any, Dict, List, Optional

MIN_PCT = 1.0
OTHERS = "Otros"
NO_ROLE = "Sin rol"


# Sectores de yfinance, en español (Distribución e informes)
SECTOR_ES = {
    "Technology": "Tecnología",
    "Healthcare": "Salud",
    "Financial Services": "Servicios Financieros",
    "Consumer Cyclical": "Consumo Cíclico",
    "Industrials": "Industria",
    "Communication Services": "Servicios de Comunicación",
    "Consumer Defensive": "Consumo Defensivo",
    "Energy": "Energía",
    "Utilities": "Servicios Públicos",
    "Real Estate": "Inmobiliario",
    "Basic Materials": "Materiales Básicos",
}

# Industrias (subsector) de yfinance, en español; las que no estén aquí salen como las da Yahoo
INDUSTRY_ES = {
    "Software - Infrastructure": "Software de infraestructura", "Software - Application": "Software de aplicaciones",
    "Semiconductors": "Semiconductores", "Semiconductor Equipment & Materials": "Equipos de semiconductores",
    "Consumer Electronics": "Electrónica de consumo", "Computer Hardware": "Hardware informático",
    "Information Technology Services": "Servicios informáticos", "Electronic Components": "Componentes electrónicos",
    "Communication Equipment": "Equipos de comunicación", "Scientific & Technical Instruments": "Instrumentos técnicos",
    "Electronics & Computer Distribution": "Distribución de electrónica", "Solar": "Energía solar",
    "Internet Content & Information": "Contenido e información en internet", "Internet Retail": "Comercio electrónico",
    "Telecom Services": "Telecomunicaciones", "Entertainment": "Entretenimiento", "Electronic Gaming & Multimedia": "Videojuegos",
    "Advertising Agencies": "Publicidad", "Broadcasting": "Radiodifusión", "Publishing": "Editoriales",
    "Travel Services": "Servicios de viajes", "Lodging": "Alojamiento", "Resorts & Casinos": "Resorts y casinos",
    "Gambling": "Juego", "Restaurants": "Restauración", "Leisure": "Ocio", "Auto Manufacturers": "Fabricantes de automóviles",
    "Auto Parts": "Componentes de automoción", "Auto & Truck Dealerships": "Concesionarios", "Apparel Retail": "Moda (distribución)",
    "Apparel Manufacturing": "Moda (fabricación)", "Luxury Goods": "Artículos de lujo", "Footwear & Accessories": "Calzado y accesorios",
    "Specialty Retail": "Comercio especializado", "Home Improvement Retail": "Bricolaje y hogar", "Department Stores": "Grandes almacenes",
    "Furnishings, Fixtures & Appliances": "Mobiliario y electrodomésticos", "Residential Construction": "Construcción residencial",
    "Personal Services": "Servicios personales", "Packaging & Containers": "Envases y embalajes",
    "Discount Stores": "Tiendas de descuento", "Grocery Stores": "Supermercados", "Packaged Foods": "Alimentación envasada",
    "Beverages - Non-Alcoholic": "Bebidas sin alcohol", "Beverages - Brewers": "Cerveceras", "Beverages - Wineries & Distilleries": "Vinos y licores",
    "Confectioners": "Confitería", "Farm Products": "Productos agrícolas", "Household & Personal Products": "Hogar y cuidado personal",
    "Tobacco": "Tabaco", "Education & Training Services": "Educación y formación",
    "Drug Manufacturers - General": "Farmacéuticas (grandes)", "Drug Manufacturers - Specialty & Generic": "Farmacéuticas (especializadas y genéricos)",
    "Biotechnology": "Biotecnología", "Medical Devices": "Productos sanitarios", "Medical Instruments & Supplies": "Instrumental médico",
    "Diagnostics & Research": "Diagnóstico e investigación", "Healthcare Plans": "Seguros de salud", "Medical Care Facilities": "Centros sanitarios",
    "Health Information Services": "Información sanitaria", "Medical Distribution": "Distribución sanitaria",
    "Banks - Diversified": "Banca diversificada", "Banks - Regional": "Banca regional", "Credit Services": "Servicios de crédito",
    "Asset Management": "Gestión de activos", "Capital Markets": "Mercados de capitales", "Financial Data & Stock Exchanges": "Datos financieros y bolsas",
    "Insurance - Diversified": "Seguros diversificados", "Insurance - Property & Casualty": "Seguros de daños", "Insurance - Life": "Seguros de vida",
    "Insurance - Reinsurance": "Reaseguros", "Insurance Brokers": "Corredurías de seguros", "Financial Conglomerates": "Conglomerados financieros",
    "Mortgage Finance": "Financiación hipotecaria", "Shell Companies": "Sociedades vehículo",
    "Aerospace & Defense": "Aeroespacial y defensa", "Specialty Industrial Machinery": "Maquinaria industrial", "Farm & Heavy Construction Machinery": "Maquinaria pesada y agrícola",
    "Engineering & Construction": "Ingeniería y construcción", "Building Products & Equipment": "Productos de construcción",
    "Electrical Equipment & Parts": "Material eléctrico", "Specialty Business Services": "Servicios a empresas", "Consulting Services": "Consultoría",
    "Staffing & Employment Services": "Empleo y selección", "Rental & Leasing Services": "Alquiler y leasing", "Conglomerates": "Conglomerados",
    "Railroads": "Ferrocarriles", "Trucking": "Transporte por carretera", "Airlines": "Aerolíneas", "Airports & Air Services": "Aeropuertos",
    "Marine Shipping": "Transporte marítimo", "Integrated Freight & Logistics": "Logística", "Waste Management": "Gestión de residuos",
    "Security & Protection Services": "Seguridad y protección", "Metal Fabrication": "Transformados metálicos", "Tools & Accessories": "Herramientas",
    "Pollution & Treatment Controls": "Control de contaminación", "Infrastructure Operations": "Operación de infraestructuras",
    "Industrial Distribution": "Distribución industrial", "Business Equipment & Supplies": "Equipos de oficina",
    "Oil & Gas Integrated": "Petróleo y gas integrado", "Oil & Gas E&P": "Exploración y producción de petróleo", "Oil & Gas Midstream": "Petróleo y gas (transporte)",
    "Oil & Gas Refining & Marketing": "Refino y distribución", "Oil & Gas Equipment & Services": "Servicios petrolíferos", "Uranium": "Uranio", "Thermal Coal": "Carbón térmico",
    "Utilities - Regulated Electric": "Eléctricas reguladas", "Utilities - Regulated Gas": "Gas regulado", "Utilities - Diversified": "Utilities diversificadas",
    "Utilities - Renewable": "Renovables", "Utilities - Independent Power Producers": "Productores independientes de energía", "Utilities - Regulated Water": "Agua regulada",
    "REIT - Specialty": "REIT especializado", "REIT - Industrial": "REIT industrial", "REIT - Retail": "REIT comercial", "REIT - Residential": "REIT residencial",
    "REIT - Office": "REIT de oficinas", "REIT - Healthcare Facilities": "REIT sanitario", "REIT - Diversified": "REIT diversificado", "Real Estate Services": "Servicios inmobiliarios",
    "Real Estate - Development": "Promoción inmobiliaria", "Real Estate - Diversified": "Inmobiliario diversificado",
    "Gold": "Oro", "Silver": "Plata", "Copper": "Cobre", "Steel": "Acero", "Aluminum": "Aluminio", "Specialty Chemicals": "Química de especialidad", "Chemicals": "Química",
    "Agricultural Inputs": "Insumos agrícolas", "Building Materials": "Materiales de construcción", "Other Industrial Metals & Mining": "Minería de metales industriales",
    "Other Precious Metals & Mining": "Minería de metales preciosos", "Lumber & Wood Production": "Madera", "Paper & Paper Products": "Papel",
}

# Países de yfinance, en español (el Resumen de la ficha)
COUNTRY_ES = {
    "United States": "EE. UU.", "United Kingdom": "Reino Unido", "Germany": "Alemania", "France": "Francia", "Spain": "España",
    "Netherlands": "Países Bajos", "Sweden": "Suecia", "Switzerland": "Suiza", "Italy": "Italia", "Denmark": "Dinamarca",
    "Norway": "Noruega", "Finland": "Finlandia", "Poland": "Polonia", "Canada": "Canadá", "Mexico": "México",
    "Brazil": "Brasil", "Japan": "Japón", "Ireland": "Irlanda", "Belgium": "Bélgica", "Taiwan": "Taiwán",
    "South Korea": "Corea del Sur", "Luxembourg": "Luxemburgo", "Singapore": "Singapur",
}


def _slices(totals: Dict[str, float], total: float, min_pct: float = MIN_PCT) -> List[Dict[str, Any]]:
    """[{label, value, pct}] de mayor a menor; lo de menos de min_pct, junto en «Otros» (con quién lo forma)."""
    rows = sorted(({"label": k, "value": v, "pct": 100 * v / total} for k, v in totals.items() if v > 0),
                  key=lambda r: -r["value"])
    big = [r for r in rows if r["pct"] >= min_pct]
    small = [r for r in rows if r["pct"] < min_pct]
    if len(small) == 1:          # agrupar uno solo no ahorra nada
        big += small
    elif small:
        big.append({"label": OTHERS, "value": sum(r["value"] for r in small), "pct": sum(r["pct"] for r in small),
                    "members": [r["label"] for r in small]})
    return big


def _sum_by(positions: List[Dict[str, Any]], key: str, default: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for p in positions:
        k = p.get(key) or default
        out[k] = out.get(k, 0.0) + p["value"]
    return out


def build(positions: List[Dict[str, Any]], roles: List[Dict[str, Any]], cash: float = 0.0) -> Optional[Dict[str, Any]]:
    """positions: [{ticker, name, value (EUR), currency, sector, country, role}]; roles: los de portfolio_roles.yaml.
    cash: liquidez del bróker en euros. Solo entra en la divisa (es exposición real al euro) y en su propio %; los pesos,
    roles, sectores y países siguen siendo de lo invertido."""
    positions = [p for p in positions if (p.get("value") or 0) > 0]
    total = sum(p["value"] for p in positions)
    if not total:
        return None
    weights = sorted((100 * p["value"] / total for p in positions), reverse=True)
    names = {p["ticker"]: p.get("name") or p["ticker"] for p in positions}
    assets = _slices({p["ticker"]: p["value"] for p in positions}, total)
    for a in assets:
        a["ticker"] = a["label"] if a["label"] != OTHERS else None
        a["name"] = names.get(a["label"], a["label"])

    by_role = _sum_by(positions, "role", NO_ROLE)
    role_rows = []
    for r in roles:
        pct = 100 * by_role.get(r["key"], 0.0) / total
        role_rows.append({"key": r["key"], "label": r["name"], "color": r.get("color"), "pct": pct,
                          "value": by_role.get(r["key"], 0.0), "min": r.get("min"), "max": r.get("max"),
                          "band": None if r.get("min") is None else ("bajo" if pct < r["min"] else "alto" if pct > r["max"] else "en_rango")})
    if by_role.get(NO_ROLE):
        role_rows.append({"key": None, "label": NO_ROLE, "color": None, "pct": 100 * by_role[NO_ROLE] / total,
                          "value": by_role[NO_ROLE], "min": None, "max": None, "band": None,
                          "members": sorted(p["ticker"] for p in positions if not p.get("role"))})

    cash = max(cash or 0.0, 0.0)
    by_ccy = _sum_by(positions, "currency", "?")
    if cash:
        by_ccy["EUR"] = by_ccy.get("EUR", 0.0) + cash
    currency = _slices(by_ccy, total + cash)
    return {
        "total": total,
        "concentration": {
            "max_ticker": max(positions, key=lambda p: p["value"])["ticker"], "max_pct": weights[0],
            "top5_pct": sum(weights[:5]), "positions": len(positions),
            # número efectivo de posiciones: 1 / Σw² (con N posiciones iguales sale N)
            "effective_n": 1 / sum((w / 100) ** 2 for w in weights),
            "main_currency": currency[0]["label"], "main_currency_pct": currency[0]["pct"],
        },
        "assets": assets,
        "roles": role_rows,
        "currency": currency,
        "cash": {"value": cash, "pct": 100 * cash / (total + cash)} if cash else None,
        "sector": _slices(_sum_by(positions, "sector", "Desconocido"), total),
        "country": _slices(_sum_by(positions, "country", "Desconocido"), total),
    }

"""
Datos de referencia estáticos del dominio: talleres, modelos de vehículo,
catálogo de operaciones (con baremo e intervalos de mantenimiento), códigos
de avería OBD (DTC), categorías de pieza y proveedores.

Son la "física" del mundo simulado: el resto de entidades se generan a partir
de aquí, y por eso las relaciones tienen sentido (un eléctrico no lleva
cambio de aceite, un P0300 sugiere bujías o bobina, etc.).
"""
from __future__ import annotations

TALLERES = [
    # taller_id, nombre, ciudad, cp, lat, lon, tarifa_hora, fecha_apertura
    ("T01", "Talleres Vallecas", "Madrid", "28031", 40.379, -3.623, 52.0, "2009-03-02"),
    ("T02", "Talleres Getafe Norte", "Getafe", "28903", 40.318, -3.722, 48.0, "2014-09-15"),
    ("T03", "Talleres Alcalá Centro", "Alcalá de Henares", "28807", 40.484, -3.366, 50.0, "2018-01-08"),
    ("T04", "Talleres Leganés Sur", "Leganés", "28914", 40.320, -3.770, 49.0, "2021-05-03"),
    ("T05", "Talleres Móstoles", "Móstoles", "28938", 40.322, -3.865, 47.0, "2023-02-13"),
]

# marca, modelo, [combustibles], segmento, año desde, WMI
MODELOS_BASE = [
    ("Seat", "Ibiza", ["gasolina", "diesel"], "B", 2008, "VSS"),
    ("Seat", "León", ["gasolina", "diesel", "hibrido"], "C", 2005, "VSS"),
    ("Seat", "Arona", ["gasolina"], "SUV-B", 2017, "VSS"),
    ("Volkswagen", "Golf", ["gasolina", "diesel", "hibrido"], "C", 2004, "WVW"),
    ("Volkswagen", "Polo", ["gasolina", "diesel"], "B", 2009, "WVW"),
    ("Volkswagen", "ID.3", ["electrico"], "C", 2020, "WVW"),
    ("Renault", "Clio", ["gasolina", "diesel", "hibrido"], "B", 2006, "VF1"),
    ("Renault", "Mégane", ["gasolina", "diesel"], "C", 2008, "VF1"),
    ("Renault", "Zoe", ["electrico"], "B", 2013, "VF1"),
    ("Renault", "Kangoo", ["diesel"], "furgoneta", 2008, "VF1"),
    ("Peugeot", "208", ["gasolina", "diesel", "electrico"], "B", 2012, "VF3"),
    ("Peugeot", "308", ["gasolina", "diesel"], "C", 2008, "VF3"),
    ("Peugeot", "3008", ["gasolina", "diesel", "hibrido"], "SUV-C", 2016, "VF3"),
    ("Citroën", "C3", ["gasolina", "diesel"], "B", 2009, "VF7"),
    ("Citroën", "C4", ["gasolina", "diesel", "electrico"], "C", 2010, "VF7"),
    ("Citroën", "Berlingo", ["diesel"], "furgoneta", 2008, "VF7"),
    ("Toyota", "Corolla", ["hibrido"], "C", 2019, "SB1"),
    ("Toyota", "Yaris", ["gasolina", "hibrido"], "B", 2011, "VNK"),
    ("Toyota", "C-HR", ["hibrido"], "SUV-C", 2017, "NMT"),
    ("Dacia", "Sandero", ["gasolina", "glp"], "B", 2012, "UU1"),
    ("Dacia", "Duster", ["gasolina", "diesel", "glp"], "SUV-B", 2010, "UU1"),
    ("Kia", "Niro", ["hibrido", "electrico"], "SUV-C", 2016, "KNA"),
    ("Kia", "Sportage", ["gasolina", "diesel", "hibrido"], "SUV-C", 2010, "KNA"),
    ("Hyundai", "Tucson", ["gasolina", "diesel", "hibrido"], "SUV-C", 2015, "KMH"),
    ("Hyundai", "i30", ["gasolina", "diesel"], "C", 2008, "KMH"),
    ("Ford", "Focus", ["gasolina", "diesel"], "C", 2005, "WF0"),
    ("Ford", "Fiesta", ["gasolina", "diesel"], "B", 2008, "WF0"),
    ("Ford", "Transit", ["diesel"], "furgoneta", 2006, "WF0"),
    ("Opel", "Corsa", ["gasolina", "diesel", "electrico"], "B", 2007, "W0L"),
    ("Opel", "Astra", ["gasolina", "diesel"], "C", 2005, "W0L"),
    ("BMW", "Serie 3", ["gasolina", "diesel", "hibrido"], "D", 2005, "WBA"),
    ("Mercedes-Benz", "Clase A", ["gasolina", "diesel"], "C", 2012, "WDD"),
    ("Audi", "A3", ["gasolina", "diesel"], "C", 2004, "WAU"),
    ("Nissan", "Qashqai", ["gasolina", "diesel", "hibrido"], "SUV-C", 2007, "SJN"),
    ("Nissan", "Leaf", ["electrico"], "C", 2011, "SJN"),
    ("Fiat", "500", ["gasolina", "hibrido"], "A", 2008, "ZFA"),
    ("Skoda", "Octavia", ["gasolina", "diesel"], "C", 2005, "TMB"),
    ("Tesla", "Model 3", ["electrico"], "D", 2019, "5YJ"),
    ("MG", "ZS", ["gasolina", "electrico"], "SUV-B", 2019, "LSJ"),
]

COMBUSTION = ["gasolina", "diesel", "glp", "hibrido"]
TODOS = ["gasolina", "diesel", "glp", "hibrido", "electrico"]

# operacion_id, descripcion, familia, horas_baremo, intervalo_km, intervalo_meses,
# [(categoria_pieza, cantidad)], combustibles aplicables, tipo (mantenimiento|reparacion|siniestro)
OPERACIONES = [
    ("OP-ACE-01", "Cambio de aceite y filtro", "mantenimiento", 0.8, 15000, 12, [("aceite", 5), ("filtro_aceite", 1)], COMBUSTION, "mantenimiento"),
    ("OP-FAI-01", "Sustitución filtro de aire", "mantenimiento", 0.3, 30000, 24, [("filtro_aire", 1)], COMBUSTION, "mantenimiento"),
    ("OP-FHA-01", "Sustitución filtro de habitáculo", "mantenimiento", 0.3, 20000, 12, [("filtro_habitaculo", 1)], TODOS, "mantenimiento"),
    ("OP-FCO-01", "Sustitución filtro de combustible", "mantenimiento", 0.6, 40000, 36, [("filtro_combustible", 1)], ["diesel"], "mantenimiento"),
    ("OP-BUJ-01", "Sustitución de bujías", "encendido", 0.9, 60000, 48, [("bujia", 4)], ["gasolina", "glp", "hibrido"], "mantenimiento"),
    ("OP-LFR-01", "Cambio de líquido de frenos", "frenos", 0.7, None, 24, [("liquido_frenos", 1)], TODOS, "mantenimiento"),
    ("OP-DIS-01", "Kit de distribución y bomba de agua", "motor", 4.5, 120000, 72, [("kit_distribucion", 1), ("bomba_agua", 1)], ["gasolina", "diesel", "glp"], "mantenimiento"),
    ("OP-REV-EV", "Revisión vehículo eléctrico", "mantenimiento", 1.0, 30000, 24, [("filtro_habitaculo", 1)], ["electrico"], "mantenimiento"),
    ("OP-PFD-01", "Pastillas de freno delanteras", "frenos", 1.0, 35000, None, [("pastilla_freno", 1)], TODOS, "desgaste"),
    ("OP-PFT-01", "Pastillas de freno traseras", "frenos", 1.0, 50000, None, [("pastilla_freno", 1)], TODOS, "desgaste"),
    ("OP-DFD-01", "Discos y pastillas delanteros", "frenos", 1.8, 70000, None, [("disco_freno", 2), ("pastilla_freno", 1)], TODOS, "desgaste"),
    ("OP-NEU-02", "Sustitución de 2 neumáticos", "neumaticos", 0.6, 40000, None, [("neumatico", 2)], TODOS, "desgaste"),
    ("OP-NEU-04", "Sustitución de 4 neumáticos", "neumaticos", 1.0, 45000, None, [("neumatico", 4)], TODOS, "desgaste"),
    ("OP-ALI-01", "Alineación de dirección", "neumaticos", 0.7, None, None, [], TODOS, "desgaste"),
    ("OP-AMO-01", "Amortiguadores delanteros", "suspension", 2.0, 90000, None, [("amortiguador", 2)], TODOS, "desgaste"),
    ("OP-EMB-01", "Sustitución de embrague", "transmision", 5.5, 150000, None, [("kit_embrague", 1)], ["gasolina", "diesel", "glp"], "desgaste"),
    ("OP-ESC-01", "Escobillas limpiaparabrisas", "carroceria", 0.2, None, 12, [("escobilla", 2)], TODOS, "desgaste"),
    ("OP-BAT-01", "Sustitución de batería 12V", "electricidad", 0.4, None, 54, [("bateria", 1)], TODOS, "desgaste"),
    ("OP-AAC-01", "Carga de aire acondicionado", "climatizacion", 0.8, None, 30, [("gas_ac", 1)], TODOS, "desgaste"),
    ("OP-DIA-01", "Diagnosis electrónica", "electricidad", 0.5, None, None, [], TODOS, "reparacion"),
    ("OP-PRE-ITV", "Revisión pre-ITV", "inspeccion", 0.8, None, None, [], TODOS, "reparacion"),
    ("OP-INY-01", "Sustitución de inyector", "alimentacion", 2.5, None, None, [("inyector", 1)], ["diesel"], "reparacion"),
    ("OP-EGR-01", "Sustitución de válvula EGR", "alimentacion", 3.0, None, None, [("valvula_egr", 1)], ["diesel"], "reparacion"),
    ("OP-SON-01", "Sustitución de sonda lambda", "escape", 0.8, None, None, [("sonda_lambda", 1)], ["gasolina", "glp", "hibrido"], "reparacion"),
    ("OP-BOB-01", "Sustitución de bobina de encendido", "encendido", 0.6, None, None, [("bobina", 1)], ["gasolina", "glp", "hibrido"], "reparacion"),
    ("OP-ALT-01", "Sustitución de alternador", "electricidad", 2.2, None, None, [("alternador", 1)], COMBUSTION, "reparacion"),
    ("OP-ARR-01", "Sustitución de motor de arranque", "electricidad", 1.8, None, None, [("motor_arranque", 1)], ["gasolina", "diesel", "glp"], "reparacion"),
    ("OP-TER-01", "Sustitución de termostato", "refrigeracion", 1.2, None, None, [("termostato", 1)], COMBUSTION, "reparacion"),
    ("OP-CAT-01", "Sustitución de catalizador", "escape", 2.0, None, None, [("catalizador", 1)], ["gasolina", "glp", "hibrido"], "reparacion"),
    ("OP-CHA-01", "Reparación de chapa y pintura", "carroceria", 6.0, None, None, [("pintura", 2)], TODOS, "siniestro"),
    ("OP-LUN-01", "Sustitución de luna parabrisas", "carroceria", 1.5, None, None, [("luna", 1)], TODOS, "siniestro"),
]

# dtc, descripcion, severidad (baja|media|alta), operacion sugerida, combustibles donde aparece
CODIGOS_DTC = [
    ("P0300", "Fallo de encendido aleatorio detectado", "alta", "OP-BUJ-01", ["gasolina", "glp", "hibrido"]),
    ("P0301", "Fallo de encendido cilindro 1", "alta", "OP-BOB-01", ["gasolina", "glp", "hibrido"]),
    ("P0302", "Fallo de encendido cilindro 2", "alta", "OP-BOB-01", ["gasolina", "glp", "hibrido"]),
    ("P0171", "Mezcla demasiado pobre (banco 1)", "media", "OP-DIA-01", ["gasolina", "glp", "hibrido"]),
    ("P0420", "Eficiencia del catalizador baja", "media", "OP-CAT-01", ["gasolina", "glp", "hibrido"]),
    ("P0130", "Avería circuito sonda lambda", "media", "OP-SON-01", ["gasolina", "glp", "hibrido"]),
    ("P0401", "Flujo EGR insuficiente", "media", "OP-EGR-01", ["diesel"]),
    ("P0087", "Presión de rail de combustible baja", "alta", "OP-INY-01", ["diesel"]),
    ("P0201", "Avería circuito inyector cilindro 1", "alta", "OP-INY-01", ["diesel"]),
    ("P0128", "Temperatura de refrigerante por debajo del termostato", "baja", "OP-TER-01", COMBUSTION),
    ("P0562", "Tensión del sistema baja", "media", "OP-BAT-01", TODOS),
    ("P0620", "Avería circuito de control del alternador", "alta", "OP-ALT-01", COMBUSTION),
    ("P0615", "Avería circuito relé de arranque", "media", "OP-ARR-01", ["gasolina", "diesel", "glp"]),
    ("C0035", "Sensor de velocidad rueda delantera izquierda", "media", "OP-DIA-01", TODOS),
    ("C0040", "Sensor de velocidad rueda delantera derecha", "media", "OP-DIA-01", TODOS),
    ("C1201", "Desgaste de pastillas de freno", "baja", "OP-PFD-01", TODOS),
    ("B1325", "Tensión de batería fuera de rango", "baja", "OP-BAT-01", TODOS),
    ("P0A80", "Sustituir batería híbrida (degradación)", "alta", "OP-DIA-01", ["hibrido"]),
    ("P1E00", "Aislamiento alta tensión degradado", "alta", "OP-DIA-01", ["electrico"]),
    ("U0100", "Pérdida de comunicación con ECU motor", "alta", "OP-DIA-01", TODOS),
]

# categoria, rango coste (€), margen PVP, marcas, stock_min, stock_max (por taller)
CATEGORIAS_PIEZA = {
    "aceite": ((5.5, 11.0), 1.9, ["Castrol", "Repsol", "Total", "Mobil"], 60, 200),
    "filtro_aceite": ((3.0, 9.0), 2.0, ["Mann-Filter", "Bosch", "Mahle"], 20, 60),
    "filtro_aire": ((6.0, 18.0), 1.9, ["Mann-Filter", "Bosch", "Mahle"], 10, 30),
    "filtro_habitaculo": ((7.0, 20.0), 1.9, ["Mann-Filter", "Bosch", "Valeo"], 10, 30),
    "filtro_combustible": ((12.0, 35.0), 1.8, ["Mann-Filter", "Bosch", "Delphi"], 6, 18),
    "bujia": ((4.0, 14.0), 2.0, ["NGK", "Bosch", "Denso"], 24, 80),
    "liquido_frenos": ((6.0, 12.0), 2.0, ["ATE", "Bosch", "Castrol"], 8, 25),
    "kit_distribucion": ((90.0, 260.0), 1.5, ["Gates", "Contitech", "SKF"], 1, 4),
    "bomba_agua": ((35.0, 120.0), 1.6, ["SKF", "Gates", "Valeo"], 1, 4),
    "pastilla_freno": ((18.0, 60.0), 1.8, ["Brembo", "Bosch", "Ferodo", "TRW"], 8, 25),
    "disco_freno": ((25.0, 90.0), 1.7, ["Brembo", "Bosch", "TRW"], 4, 14),
    "neumatico": ((45.0, 160.0), 1.4, ["Michelin", "Continental", "Bridgestone", "Hankook"], 12, 40),
    "amortiguador": ((40.0, 140.0), 1.6, ["Monroe", "Sachs", "KYB"], 2, 8),
    "kit_embrague": ((140.0, 420.0), 1.5, ["LUK", "Sachs", "Valeo"], 1, 3),
    "escobilla": ((6.0, 22.0), 2.0, ["Bosch", "Valeo"], 10, 30),
    "bateria": ((65.0, 190.0), 1.5, ["Varta", "Bosch", "Exide"], 4, 14),
    "gas_ac": ((18.0, 45.0), 2.2, ["Honeywell", "Chemours"], 4, 12),
    "inyector": ((120.0, 380.0), 1.5, ["Bosch", "Delphi", "Denso"], 0, 2),
    "valvula_egr": ((110.0, 320.0), 1.5, ["Valeo", "Pierburg", "Wahler"], 0, 2),
    "sonda_lambda": ((35.0, 110.0), 1.7, ["Bosch", "NGK", "Denso"], 1, 5),
    "bobina": ((25.0, 80.0), 1.8, ["Bosch", "NGK", "Beru"], 2, 8),
    "alternador": ((150.0, 420.0), 1.5, ["Valeo", "Bosch", "Denso"], 0, 2),
    "motor_arranque": ((130.0, 360.0), 1.5, ["Valeo", "Bosch", "Denso"], 0, 2),
    "termostato": ((15.0, 55.0), 1.8, ["Mahle", "Wahler", "Gates"], 1, 5),
    "catalizador": ((180.0, 520.0), 1.5, ["Walker", "Bosal"], 0, 1),
    "pintura": ((30.0, 70.0), 1.8, ["Standox", "Glasurit"], 6, 20),
    "luna": ((140.0, 380.0), 1.5, ["Saint-Gobain", "Pilkington"], 0, 2),
}

# proveedor_id, razon_social, cif, plazo_dias, categorias que sirve
PROVEEDORES = [
    ("PRV-0001", "Recambios Centro Madrid S.L.", "B28411902", 1, ["aceite", "filtro_aceite", "filtro_aire", "filtro_habitaculo", "filtro_combustible", "bujia", "liquido_frenos", "escobilla"]),
    ("PRV-0002", "Distribuciones Frenoauto S.A.", "A78204417", 2, ["pastilla_freno", "disco_freno", "liquido_frenos"]),
    ("PRV-0003", "Neumáticos del Sur S.L.", "B91537263", 2, ["neumatico"]),
    ("PRV-0004", "Eléctrica Automoción Henares S.L.", "B83920157", 3, ["bateria", "alternador", "motor_arranque", "bobina", "sonda_lambda"]),
    ("PRV-0005", "Motor Parts Iberia S.A.", "A28937461", 4, ["kit_distribucion", "bomba_agua", "kit_embrague", "termostato", "amortiguador"]),
    ("PRV-0006", "Inyección Diésel Getafe S.L.", "B86102934", 5, ["inyector", "valvula_egr", "filtro_combustible"]),
    ("PRV-0007", "Climatización Vehículos S.L.U.", "B87455102", 2, ["gas_ac"]),
    ("PRV-0008", "Escapes y Catalizadores Levante S.L.", "B97321845", 5, ["catalizador", "sonda_lambda"]),
    ("PRV-0009", "Pinturas Carrocería Industrial S.A.", "A80456129", 2, ["pintura"]),
    ("PRV-0010", "Lunas y Cristales Express S.L.", "B84719263", 1, ["luna"]),
    ("PRV-0011", "Autorecambios Mayorista Ibérica S.A.", "A46102938", 3, ["aceite", "pastilla_freno", "bateria", "amortiguador", "escobilla", "bujia"]),
]

ROLES_PLANTILLA = [
    # rol, número por taller (escala 1), coste_hora
    ("jefe_taller", 1, 28.0),
    ("asesor", 2, 19.0),
    ("recepcion", 1, 15.0),
    ("almacen", 1, 16.0),
    ("mecanico", 5, 18.0),
]

NIF_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
VIN_CHARS = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"
MATRICULA_LETTERS = "BCDFGHJKLMNPRSTVWXYZ"

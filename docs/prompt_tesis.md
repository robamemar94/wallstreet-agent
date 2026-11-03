# Prompt para generar una tesis de inversión

Para pegar en un chat de IA (Claude, Gemini, ChatGPT) al crear o rehacer una tesis. Recoge lo aprendido al revisar
MSFT, GOOGL, NVDA, OMAB, ROL, HLMA y SAF (29/10/2026): así la tesis encaja en Alpha-Flow sin tener que corregirla luego.
Sustituye `<EMPRESA>`, `<TICKER>` y `<FECHA>`.

---

```text
Escribe la tesis de inversión de <EMPRESA> (<TICKER>) a fecha <FECHA>, en español, en Markdown.
Busca los datos más recientes (último informe anual y trimestral, call, guía de la dirección) y cita la fuente de cada cifra.

## Reglas de forma
- NADA de precios: ni precio de referencia, ni precios objetivo, ni zonas de compra/venta en moneda, ni valores futuros
  de la acción, ni pesos de cartera. La valoración va SOLO con múltiplos.
- Separa siempre hechos (con fuente), inferencias y lo que no sabemos (N/D). No inventes precisión.
- Usa una sola definición por cifra: si la empresa publica cifras ajustadas, usa siempre las ajustadas y dilo
  (no mezcles EBIT estatutario con FCF ajustado).
- Los resultados del último trimestre sirven para calibrar, no para rellenar la tesis: nada de volcados trimestrales.
- Marca como «aprox.» cualquier múltiplo de pares o media histórica que no puedas verificar.

## Estructura (usa exactamente estos apartados)
1. Estado y resumen: veredicto (INTACTA / VIGILANCIA / DEBILITADA / ROTA), la tesis en 3–4 frases y la pregunta que de
   verdad importa hoy.
2. Negocio: qué compra el cliente, cómo una venta se convierte en FCF por acción, segmentos con su peso, unit economics.
3. Ventaja competitiva y disrupción: moat, competidores concretos, qué tecnología o cambio podría romperlo.
4. Crecimiento y asignación de capital: algoritmo de crecimiento, guía vigente de la dirección, M&A (múltiplos pagados),
   recompras, deuda.
5. Calidad financiera: márgenes, conversión de caja, ROIC con FÓRMULA FIJA escrita.
6. Hipótesis H1…Hn: cada una con la evidencia a favor y en contra.
7. Cuadro de mando (ver abajo).
8. Kill switches (ver abajo).
9. Matriz de riesgos: tabla «Riesgo | Prob. | Impacto | Señal de alarma | Dónde se vigila». Incluye concentración de
   clientes o proveedores si algún cliente pesa >10% de las ventas.
10. Valoración por múltiplos (ver abajo).
11. Opciones de futuro: upside que NO se paga en la valoración base, cada una con cómo se sigue.
12. Catalizadores con fecha (próximos 12–18 meses): resultados, guía anual, días del inversor, regulación, pares.
13. Preguntas maestras: 8–10, lo cualitativo que no cabe en un KPI. Que no repitan un KPI ni dependan de un trimestre.

## Cuadro de mando: 8–10 KPIs como máximo
- Solo KPIs que muevan la tesis. Si un dato no cambia ninguna decisión, fuera.
- Cada KPI con: nombre, cómo se mide (fórmula), fuente exacta (documento y tabla), frecuencia, umbral verde y rojo
  (el ámbar es lo de en medio), dirección (más alto o más bajo es mejor) y dato de partida con fecha.
- Calibra los umbrales con la guía vigente y el histórico: el verde tiene que ser alcanzable y el rojo, raro.
  Un KPI que siempre sale verde (o siempre ámbar) no informa: cámbialo.
- Al menos 2 KPIs ADELANTADOS (anticipan el problema antes que las cuentas) y uno de DISRUPCIÓN medido EN EL
  DISRUPTOR (su escala, sus ciudades, sus clientes), no solo en las cifras de la empresa, que llegan tarde.
  Ej.: viajes semanales de Waymo con app propia para Uber; reservas vía agentes de IA para Booking.
- Al menos uno que compare con un competidor (¿es la empresa o es el sector?).
- Prefiere cifras acumuladas (12 meses, 4 trimestres, media de 3 años) a trimestres sueltos cuando el dato es ruidoso.
  Indica qué hay que normalizar (impuestos extraordinarios, desinversiones, divisa).
- Evita duplicados: si dos KPIs dan la misma señal, quédate con uno. Nada de KPIs cualitativos con semáforo manual:
  lo cualitativo va a preguntas maestras.
- Puedes añadir 1–2 «guardrails» (deuda, liquidez) que no puntúan.

## Kill switches: 3–5
- Reglas exactas y medibles con persistencia: «X < umbral en dos cierres seguidos», nunca «se deteriora durante años».
- Pueden ser por evento si el evento es objetivo (p. ej. pérdida de un contrato concreto).
- Comprueba cada condición con los datos de HOY: si una parte ya se cumple, el umbral está mal puesto.
- Di qué estado provoca cada uno (DEBILITADA o ROTA).

## Valoración
- Elige el múltiplo que mejor encaje (EV/EBITDA, EV/EBIT, PER a 12 meses vista, P/FCF) y explica por qué; uno más de
  contraste.
- Bandas: barata / razonable / cara / muy cara, justificadas con el rango histórico de 5–10 años y 3–5 pares.
- Di en qué banda está hoy.
- Escenarios: bajista severo, bajista, base y alcista, CADA UNO CON PROBABILIDAD (suman 100%), crecimiento anual del
  BPA o FCF por acción, múltiplo terminal y qué tendría que pasar. El bajista severo es el riesgo principal materializado.
- No asumas a la vez crecimiento alto, margen al alza y múltiplo terminal alto.
- Calcula la rentabilidad anual esperada ponderada (crecimiento + cambio del múltiplo + dividendo) y compárala con un 15%.
```

---

**Después**, para cargarla en Alpha-Flow: guardar el documento en `data/theses/`, transcribirlo a
`config/theses/<ticker>.yaml` + `.md` (pedírselo a Claude Code) e importarlo. Si la tesis no lleva precio, el YAML debe
decir `reference_price: null`.

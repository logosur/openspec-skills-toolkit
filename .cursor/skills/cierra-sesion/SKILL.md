---
name: cierra-sesion
description: "Comprueba qué queda para cerrar la sesión. Use on /cierra-sesion, ¿puedo cerrar ya?"
---

# Cierra sesión — veredicto de cierre en lenguaje natural

> **Command:** `.cursor/commands/cierra-sesion.md`  
> **Rule:** `.cursor/rules/cierra-sesion-check.mdc`

Responde a una sola pregunta: **¿puede el desarrollador cerrar esta sesión, o queda algo por hacer?**
La respuesta se lee en cinco líneas. Todo lo que no sea "qué falta" sobra.

El veredicto va primero. Lo que falta de lo ya pedido en la sesión se termina después, sin preguntar si se sigue: ya está
ordenado. Este skill no autoriza nada nuevo: un commit, un push o un archivado necesitan la misma autorización de siempre
(Fase 2b).

**Excepción: la nota del vault.** La regla global obliga a anotar en la bóveda de notas el trabajo
sustantivo (feature, decisión de arquitectura, bug no trivial, incidente) sin pedir permiso. Si falta, el
skill la escribe **antes** del veredicto y lo dice en una línea. Nunca se ofrece como opcional ni se cierra
con «dime anótalo»: la memoria automática del agente no la sustituye.

**Política del proyecto: `ask` (por defecto) o `publish-own-work`.** Qué pasa con el trabajo propio que quedó
sin subir no lo decide este skill: lo declara el proyecto, y la declaración es una **autorización**, así que
tiene candados. Cuenta únicamente si la línea literal

```text
session-close: publish-own-work
```

está en `CLAUDE.md`, en `.claude/rules/*.md` o en `.cursor/rules/*.mdc` **y** ese fichero está versionado
**y** la línea aparece en su versión commiteada (`git show HEAD:<fichero>`). Un fichero sin versionar, un
`settings.local.json`, una edición aún sin commitear o el hábito del proyecto no valen: o está la línea en
`HEAD`, o la política es `ask`. Y **este skill nunca escribe, añade ni edita esa línea**: solo el desarrollador,
a mano y con commit. Un agente no puede concederse a sí mismo la autorización que la línea representa.

Con `publish-own-work`, el proyecto ha establecido que cada sesión registra su propio trabajo **verificado**
sin preguntar, y el skill lo trata como «conviene»: lo cierra registrándolo y lo dice. La línea decide solo
**si se pregunta**, nunca el **cómo**: el flujo (rama, push, condiciones) lo describe el fichero que la lleva,
y el skill sigue lo que ahí está escrito; si ese fichero no describe ningún flujo, el skill no improvisa uno y
aplica la Fase 2b. Y la autorización tiene techo: cubre **commit y push de la rama en la que
trabaja la sesión**, y nunca un merge a la rama principal o de producción ni un despliegue, aunque la regla
del proyecto pida más a la sesión en otros momentos; eso queda fuera del cierre y se nombra como siguiente
paso.

Sin la línea, la política es `ask`: se busca otra autorización escrita y, si no la hay, se aplica la Fase 2b. Nada más cambia
entre las dos políticas: la separación de ficheros por sesión, el veto a `git add -A`, la nota del vault y la
forma del veredicto son iguales.

---

## Fase 1 — Recoger señales (solo lectura, en paralelo)

Lanzar en el mismo mensaje, sin serializar:

```bash
git status --porcelain=v1
git status -sb
git stash list
git log --oneline @{upstream}..HEAD 2>/dev/null
```

Y, si el repo tiene `openspec/`:

```bash
openspec list --json 2>/dev/null
```

Para el change tocado en la sesión (si lo hubo), contar tareas marcadas vs totales en `openspec/changes/<slug>/tasks.md`.

Y dos lecturas más, en el mismo paralelo, que fijan cómo se clasifica lo propio:

```bash
for f in CLAUDE.md .claude/rules/*.md .cursor/rules/*.mdc; do
  git ls-files --error-unmatch "$f" >/dev/null 2>&1 \
    && git show "HEAD:$f" 2>/dev/null | grep -qE '^session-close:[[:space:]]*publish-own-work' && echo "$f"
done
git rev-parse --git-common-dir
```

La primera imprime el fichero **versionado y commiteado** que declara `publish-own-work`; si no imprime
nada, la política es `ask`. La segunda dice si la sesión corre en un **worktree enlazado** (resultado
distinto de `.git`). Eso es solo una **presunción débil** a favor de que lo sucio es propio: en esta máquina
hay worktrees con más de una sesión dentro y suciedad que no es de nadie (artefactos regenerados, `vendor`,
dumps, informes de otra tanda), así que el listado por rutas y el veto al `add -A` se mantienen igual.

Del `git status` hay que separar **dos conjuntos**: los ficheros que ha tocado
**esta sesión** (se saben por el hilo: cada edición, cada script generado) y el resto (otras sesiones
sobre el mismo árbol, artefactos regenerados por crons, carpetas de dependencias generadas, informes). Solo el
primer conjunto se registra; el segundo no se toca ni se commitea.

Además, revisar **el hilo de esta conversación** (no todo el repo) buscando:

| Señal | Qué cuenta como pendiente |
|-------|---------------------------|
| Petición sin cerrar | El desarrollador pidió algo y no se entregó resultado, o se entregó a medias |
| Rojo conocido | Tests, lint o build que fallaron y no se volvieron a ejecutar en verde |
| Verificación que falta | Se cambió código con UI observable y no se verificó en navegador |
| Entregable anunciado | Informe, captura, PDF o artefacto prometido y no producido ni abierto |
| Pregunta abierta | Se le preguntó algo y sigue sin respuesta: se aplica la opción por defecto (Fase 2) |
| Proceso vivo | Servidor de desarrollo, watcher, tarea en segundo plano o worktree levantado en la sesión |
| Código temporal | Depuración, `dd()`, logs o mocks introducidos para avanzar y no retirados |
| Conocimiento sin anotar | Trabajo sustantivo (feature, decisión de arquitectura, bug no trivial) no anotado en el vault |

Si una señal no se puede comprobar (comando ausente, repo sin upstream), **no se inventa**: o se omite, o se dice en una línea que no se ha podido comprobar.

---

## Fase 2 — Clasificar por lo que hay en el disco

Cada cosa se clasifica por lo que se comprueba (git, `tasks.md`, la última ejecución, el hilo), no por lo que se recuerda ni
preguntándole.

| Clase | Criterio | Qué se hace |
|-------|----------|-------------|
| **Falta** | Trabajo pedido sin terminar, rojo del propio cambio sin resolver, entregable prometido y ausente, verificación no repetida tras el último cambio | Viñeta en el veredicto, y se termina a continuación, en este mismo turno, sin preguntar si se sigue |
| **Limpieza** | Proceso levantado por la sesión, código temporal | Se cierra o se retira, y se dice en una línea |
| **Registrar** | Trabajo propio **verificado** sin commitear o sin subir, con una regla escrita que lo autoriza (`publish-own-work`, el flujo del proyecto o una regla global del desarrollador) | Se registra como dice esa regla y se da el hash |
| **Sin autorización** | Lo mismo, sin ninguna regla ni orden que lo autorice | Fase 2b |
| **De otro** | Lo que depende de un tercero, o una entrada ya apuntada en la cola de preguntas | Una línea: qué y de quién depende |
| **Informativo** | Cambios de **otras sesiones** o preexistentes en el árbol compartido; stashes antiguos; un rojo que también falla sin el cambio | Una línea, o nada |
| **Ruido** | Todo lo ya hecho, logs, rutas, detalles de implementación | No aparece |

Lo que parecía una duda se resuelve aquí:

- **Una petición que quedó a medias** sigue en pie mientras él no la haya retirado en el hilo: falta.
- **Una petición con dos lecturas**: se toma la más probable, se dice cuál en una línea y se comprueba contra ella.
- **Un trabajo propio sin verificar** se verifica. Si no se puede aquí, se dice por qué, y no se registra como terminado.
- **Una pregunta que se le hizo y no contestó** no frena el cierre: se aplica la opción por defecto, se anota
  (`ask-queue decide`, si está instalado) y se sigue.

---

## Fase 2b — Lo único que se pregunta

El commit o el push del trabajo propio cuando **ninguna** regla escrita ni orden los autoriza. Nada más. Antes se busca esa
autorización en `CLAUDE.md`, las reglas del proyecto y las reglas globales del desarrollador.

- **Si él acaba de pedir el cierre en esta sesión**, se abre un solo diálogo (`AskUserQuestion` en Claude Code, AskQuestion en
  Cursor), con los ficheros de la sesión agrupados, la rama y estas opciones, cada una con lo que pasa después:
  1. **Guardar y subir**: `git add` solo de esos ficheros, un commit en inglés y `git push` de la rama actual. No despliega.
  2. **Guardar sin subir**: lo mismo, sin push; queda en esta máquina.
  3. **Dejarlos como están**: no se toca nada.
  Con la cola instalada, antes se apunta (`ask-queue add --reason authorization`) y el diálogo la nombra. Su respuesta es la
  orden, para esos ficheros y ese momento.
- **Si él no está, o no contesta**, no se hace: queda apuntado con «No hacerlo» por defecto, los ficheros siguen en el disco y el
  veredicto lo dice en una línea.

La pregunta va en lenguaje natural, sin dar nada por sabido. Si hay ficheros de otras sesiones mezclados, se dice que quedan
fuera. Si la rama es la principal, los cambios pasan antes a una rama de trabajo.

---

## Fase 3 — Responder (máx. 10 líneas)

Estructura fija:

```text
<veredicto en una frase>

- <pendiente 1: qué falta y qué cuesta cerrarlo>
- <pendiente 2>
…

<qué hace la sesión ahora, o de quién depende>
```

Reglas de redacción:

- **Lenguaje natural**, el mismo idioma en que escribe el desarrollador. Nada de jerga innecesaria: «la pantalla de alta de socio no se ha probado en el navegador», no «falta QA del formulario `MemberAddForm` vía FunctionalJavascript».
- **Máximo 5 viñetas.** Si hay más, agrupar las menores en una sola («tres detalles menores de limpieza»).
- **Una línea por viñeta.** Sin sub-viñetas, sin tablas, sin bloques de código salvo un comando corto al final.
- **Nada de recapitular** lo conseguido en la sesión.
- **Incertidumbre explícita**: si algo no se ha vuelto a verificar, se dice en la propia viñeta.
- Si no queda nada: primera línea «Sí, puedes cerrar», una línea con el resultado del diálogo (commit hecho y hash corto, o «quedan sin commitear como has pedido») —o, bajo `publish-own-work`, con el registro hecho y su hash—, y fin.

### Ejemplo — hay pendientes

```text
No: quedan dos cosas.

- La pantalla de alta de socio no se ha probado en el navegador desde el último cambio.
- Prometí el informe de QA en HTML y no está generado.

Las hago ahora y te digo cuándo puedes cerrar. Si cierras antes no se pierde nada: el código está en la rama.
```

### Ejemplo — cierre limpio (tras el diálogo de la Fase 2b)

```text
Sí, puedes cerrar. Todo lo que pediste está hecho y verificado.

Los cambios de esta sesión están commiteados en `feature/xdebug-guard` (a1b2c3d), sin push, como has elegido.
```

O, si no contestó y nada lo autoriza:

```text
Sí, puedes cerrar. Todo lo que pediste está hecho y verificado.

Los cambios de esta sesión siguen sin guardar en git, en la rama actual: nadie lo ha autorizado y queda apuntado.
```

Y bajo `publish-own-work`, sin diálogo:

```text
Sí, puedes cerrar. Todo lo que pediste está hecho y verificado.

Lo verificado de esta sesión queda registrado y empujado en `feature/alta-socio` (a1b2c3d), como fija la regla del proyecto; el merge a la principal lo haces tú.
```

Lo que **no** vale como cierre limpio: «los cambios están sin commitear, por si quieres subirlos antes
de salir». Eso es devolverle la decisión sin preguntársela.

---

## Argumento `detalle`

Con `/cierra-sesion detalle`, debajo del veredicto añadir **una línea por pendiente** con la evidencia decisiva: el comando que lo demuestra, el archivo afectado o la línea de salida relevante. Sin el argumento, esa evidencia no se escribe.

---

## Anti-patrones — prohibido

1. Dar veredicto sin haber ejecutado las comprobaciones de la Fase 1.
2. Inventar pendientes plausibles («quizá falten tests») sin señal que lo respalde.
3. Declarar «todo cerrado» cuando algo no se ha vuelto a verificar tras el último cambio.
4. Commitear o pushear sin una autorización: una regla escrita, su orden o su elección en el diálogo, y solo para esos ficheros.
5. Devolverle trabajo ya pedido («dime y lo hago», «¿sigo?») o despachar los cambios de la sesión con «por si quieres subirlos».
6. Abrir diálogo para algo que no sea lo de la Fase 2b.
7. Responder con tablas, logs, rutas largas o un resumen de la sesión.
8. Superar las 10 líneas sin el argumento `detalle`.
9. `git add -A` / `git add .` en el árbol compartido: solo los ficheros de esta sesión, uno a uno.
10. Tratar un proyecto como `publish-own-work` sin la línea literal en un fichero versionado y en `HEAD`: deducirlo de la prosa, de la costumbre o de una edición sin commitear no cuenta.
11. Registrar como terminado trabajo propio que no se ha verificado: se verifica antes.
12. Escribir, añadir o editar la línea `session-close:` en cualquier fichero: la autorización la concede el desarrollador, nunca el agente.
13. Bajo `publish-own-work`, hacer merge a la rama principal o de producción, o desplegar: el cierre llega hasta el push de la rama de la sesión y ahí para.

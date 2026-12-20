# iFeel Pilot

Pilote les splits **AUX** (télécommande YKR-T/121E) **uniquement par la température I-FEEL** envoyée en infrarouge par un Broadlink. La consigne du split n'est jamais modifiée, donc **le split ne bipe pas**, et l'inverter n'est plus envoyé à fond à chaque relance.

La **cible** vient de RoomMind (planning, nuit, éco, fenêtres) : iFeel Pilot ne fait qu'exécuter, mesurer et apprendre.

## Principe

Le split AUX, en chauffage, avec une consigne `Sp` et une valeur I-FEEL `F` :

| Valeur I-FEEL envoyée | Effet sur le split |
|---|---|
| `F ≤ Sp − 1` | démarre (plus l'écart est grand, plus l'inverter pousse) |
| `Sp − 1 < F < Sp + 2` | garde son état |
| `F ≥ Sp + 2` | s'arrête |

iFeel Pilot choisit donc `F` en permanence :

- **Démarrage** quand la température *prévue* (température + tendance × anticipation apprise) passe sous `cible − 0,4 °C`.
- **En chauffe** : modulation de la puissance par la valeur envoyée (forte / moyenne / douce / minimale) selon l'écart à la cible. Le profil choisi décide à quel point on pousse.
- **Arrêt** quand la température prévue dépasse `cible + 0,3 °C`, avant le dépassement et pas après.
- **Anti-court-cycle** : 15 min de chauffe minimum, 12 min de repos minimum (ignorés si la pièce s'écarte de plus de 1 °C).
- **Décalage** : deux pièces du même groupe extérieur ne démarrent pas en même temps (4 min).
- **Fenêtre ouverte** : arrêt immédiat.
- Renvoi I-FEEL toutes les 3 min, et immédiatement à chaque changement.

## Ce qu'il apprend (par pièce)

- Dépassement après arrêt et creux après démarrage, utilisés pour ajuster l'anticipation.
- Vitesse de chauffe et de refroidissement (°C/h).
- Durée moyenne des cycles.

## Ce qu'il affiche

État et raison en clair, cible, écart, température prévue, valeur I-FEEL envoyée, et pour la journée : cycles, temps de chauffe, taux de marche, **% du temps dans ±0,5 °C**, écart moyen, bilan d'hier, dernier cycle.

Un tableau de bord prêt à coller est fourni dans [`dashboard/chambres.yaml`](dashboard/chambres.yaml).

## Installation (HACS)

1. HACS → ⋮ → *Dépôts personnalisés* → URL de ce dépôt, type **Intégration**.
2. Installer **iFeel Pilot**, redémarrer Home Assistant.
3. *Paramètres → Appareils et services → Ajouter → iFeel Pilot*, une fois par chambre :
   - sonde Zigbee de la pièce, entité `climate` ESPHome du split, `remote` Broadlink ;
   - cible : `sensor.roommind_<pièce>_target_temp` ;
   - capteur de fenêtre ;
   - même **groupe** pour tous les splits branchés sur le même groupe extérieur.

## Avant d'activer

- **Désactiver l'automatisation « AUX I-FEEL (sonde externe) »** de la pièce (sinon deux sources envoient des trames).
- Laisser le **contrôle climatique RoomMind coupé** pour la pièce (RoomMind ne sert qu'à fournir la cible).
- Split en **chauffage**, consigne fixe (21 °C conseillé), sans preset ni oscillation.

## Limites

- Chauffage uniquement (la trame capturée est une trame chauffage).
- Les seuils `Sp − 1` / `Sp + 2` ont été mesurés sur un split ; s'ils diffèrent, ajuster la plage dans les options.

# ETP Réunion

Site gratuit qui affiche l'**évapotranspiration (ETP)** quotidienne de chaque station météo de La Réunion, avec deux modes :

- **Planteur** : la valeur du dernier jour en grand, les 7 derniers jours et une estimation de l'eau à apporter selon la culture.
- **Technicien** : un historique interactif de 7, 30 ou 60 jours (ETP, pluie, déficit cumulé), une carte des stations, un tableau triable et l'export CSV.

## D'où viennent les données ?

- Les **données climatologiques de base quotidiennes** de Météo-France, publiées en open data sur data.gouv.fr (Licence Ouverte 2.0), fichiers du département 974.
- Si Météo-France publie l'ETP d'une station (colonne `ETPMON` ou `ETPGRILLE`), elle est affichée telle quelle.
- Sinon, le robot la **calcule** avec la méthode FAO-56 Penman-Monteith (`scripts/etp.py`). Ce calcul est vérifié sur les exemples officiels du bulletin FAO 56 (`tests/test_etp.py`). Si une mesure manque (humidité, vent ou rayonnement), elle est estimée selon la FAO-56 et la valeur est marquée « estimée ».

## Fiabilité des valeurs

| Niveau | Comment c'est obtenu | Erreur moyenne mesurée |
|---|---|---|
| Mesure Météo-France | ETP publiée par Météo-France | référence |
| Calcul complet | la station mesure tout : notre calcul FAO-56 | 0,03 mm (vérifié sur 16 stations, 2022-2026) |
| Calcul station + modèles | température de la station + rayonnement, humidité et vent de 5 modèles météo, corrigés chaque jour par l'erreur constatée aux stations Météo-France voisines | ±0,69 mm (60 derniers jours) |
| Modèle seul | pas de mesure à la station : modèles + correction par les voisins | ±0,76 mm |
| Estimation approximative (≈) | secours si aucun modèle n'est joignable : température seule | ±0,95 mm |

Chaque jour, le robot recalcule ces erreurs aux stations Météo-France (en faisant comme si elles ne mesuraient que la température, et sans utiliser la station testée pour se corriger), puis applique la meilleure méthode. AROME Outre-Mer (2,5 km) est collecté chaque jour dans `site/data/arome/`. Il sera mis en concurrence automatiquement dès qu'il aura 20 jours d'historique. Le banc d'essai complet (`scripts/validate.py`, plusieurs années) tourne chaque mois et règle la correction par les voisins.

## Appli Android

Le site est une appli installable (PWA) : sur Android, Chrome propose « Installer l'application ». Elle a sa propre icône, s'ouvre en plein écran et fonctionne hors ligne avec les dernières données reçues.

Pour obtenir un vrai fichier APK, ou un AAB pour le Play Store, aller sur [pwabuilder.com](https://www.pwabuilder.com), coller l'adresse du site, puis **Package for stores → Android**. L'appli affiche le site en ligne : chaque mise à jour du site arrive dans l'appli sans avoir à la republier.

## Mettre le site en ligne (gratuit, environ 10 minutes)

1. Créer un compte sur [github.com](https://github.com) s'il n'existe pas déjà.
2. Créer un nouveau dépôt **public**, par exemple `etp-reunion`.
3. Y envoyer tout le contenu de ce dossier, avec le dossier caché `.github` : bouton **Add file → Upload files**, puis glisser-déposer.
4. Dans le dépôt, ouvrir **Settings → Pages → Build and deployment → Source** et choisir **GitHub Actions**.
5. Onglet **Actions** → « Mise à jour quotidienne de l'ETP » → **Run workflow**.
6. Au bout de 2 à 3 minutes, le site est en ligne à l'adresse `https://<votre-pseudo>.github.io/etp-reunion/`.

Ensuite, le robot tourne **tout seul chaque matin** : il télécharge les nouvelles données, recalcule l'ETP et republie le site.

Pour avoir un nom de domaine (par exemple `etp-reunion.re`), il faut l'acheter puis le renseigner dans **Settings → Pages → Custom domain**.

## Travailler sur le site en local

```bash
python scripts/make_demo.py          # données fictives (aperçu)
python scripts/build_data.py         # vraies données (connexion internet nécessaire)
python -m http.server -d site 8000   # puis ouvrir http://localhost:8000
python -m unittest discover -s tests # tests
```

Aucune dépendance à installer : Python 3.9 ou plus suffit. Le site tient en un seul fichier, `site/index.html`, sans framework.

## Fichiers

| Fichier | Rôle |
|---|---|
| `site/index.html` | le site complet (design, animations, graphiques) |
| `site/data/etp.json` | les données lues par le site (régénérées chaque jour) |
| `scripts/build_data.py` | le robot : téléchargement, fusion et calcul |
| `scripts/etp.py` | la formule FAO-56 Penman-Monteith |
| `scripts/make_demo.py` | génère des données fictives pour tester l'affichage |
| `.github/workflows/update.yml` | l'automatisation quotidienne et la publication |

## À vérifier au premier lancement

Le robot n'a pas encore tourné sur les vrais fichiers Météo-France. Au premier lancement, ouvrir le journal de l'Action et vérifier la dernière ligne : `N stations, X valeurs Météo-France, Y valeurs calculées`.

Si le robot ne trouve pas les fichiers du 974, c'est sans doute que Météo-France a renommé ses fichiers. La recherche se trouve dans la fonction `find_resources()`.

## Limites

« Combien arroser ? » donne un ordre de grandeur : ETP × coefficient cultural (valeurs indicatives FAO-56 en pleine croissance), moins la pluie. Ce n'est pas une prescription. Le sol, le stade de la culture et le paillage changent beaucoup les besoins réels.

Les positions des stations sur la carte sont réelles, mais le contour de l'île est simplifié.

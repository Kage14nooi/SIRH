# Design system

Objectif : interface SaaS RH sobre, lisible, accessible, cohérente en clair et en sombre.

## Principes
1. **Tokens avant composants** : couleurs, rayon, ombres vivent dans `src/app/globals.css` (variables HSL). Aucune couleur en dur dans les composants (règle ESLint). Changer la marque ou ajouter un thème = modifier un seul fichier.
2. **Sémantique** : `primary`, `secondary`, `muted`, `accent`, `destructive`, `success`, `warning`, `info`, plus `sidebar-*`. Les badges et alertes utilisent la couleur à 10-15 % d'opacité sur fond neutre, avec un texte de contraste AA.
3. **Sobriété** : une couleur de marque, des neutres, des ombres légères. La barre latérale sombre dans les deux thèmes sert de repère.
4. **Accessibilité** : focus visible partout, labels reliés aux champs (`Field`), `aria-invalid` / `aria-describedby`, `aria-sort` sur les tables, `aria-current` dans la navigation, lien d'évitement, `prefers-reduced-motion` respecté, cibles tactiles >= 40 px.
5. **Responsive** : tiroir de navigation sous `lg`, tables à défilement horizontal interne, grilles qui se replient, aucun défilement horizontal de page (vérifié en e2e à 390 px).

## Tokens principaux
| Token | Clair | Sombre | Usage |
|---|---|---|---|
| `--primary` | indigo 231 62 % 46 % | indigo clair 231 78 % 68 % | actions principales, liens, focus |
| `--background` / `--card` | gris très clair / blanc | bleu nuit | fond de page / surfaces |
| `--muted-foreground` | gris 38 % | gris 68 % | texte secondaire (>= 4.5:1) |
| `--destructive` | rouge 44 % | rouge clair 66 % | suppression, erreurs |
| `--success` / `--warning` / `--info` | vert / ambre / bleu | versions claires | statuts, alertes |
| `--radius` | 0.625rem | | arrondis (`rounded-md/lg`) |

## Composants (`src/components/ui`)
Button (variantes `default | secondary | outline | ghost | destructive | link`, tailles, état `loading`), Input, NativeSelect, Field (libellé + erreur + aide), Label, Card, Badge (`default | neutral | success | warning | destructive | info | outline`), Alert (`info | success | warning | destructive`), Skeleton, Table, Dialog, DropdownMenu, Checkbox, Toaster.
Composés : `DataTable` (serveur), `SearchInput`, `PageHeader`, `RequirePermission`, `ThemeToggle`, `LocaleSwitcher`.

## Gabarit de page
`AppShell` = Sidebar (permissions) + Topbar (entreprise, thème, utilisateur) + `<main>` de largeur max 7xl. Une page = `PageHeader` (titre, description, actions) puis le contenu en `Card` ou `DataTable`. États obligatoires : chargement (Skeleton), erreur (Alert + Réessayer), vide (message), interdit (RequirePermission).

## Ajouter un module
1. Créer `features/<module>/{api.ts,schemas.ts,components/}`.
2. Ajouter la route sous `src/app/(app)/<module>/page.tsx` enveloppée de `RequirePermission`.
3. Déclarer l'entrée dans `lib/navigation.ts` (permission, groupe, icône) et les textes dans `messages/fr.json` et `en.json`.
4. Les codes de permission viennent du backend (`lib/permissions.ts` les reflète).

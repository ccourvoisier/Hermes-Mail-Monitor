Hermes Hover Bar — V5 (PySide6)
================================

MISE A JOUR DEPUIS LA V4
Fermez l'ancien widget via son icone en zone de notification > Quitter.
Extrayez ce ZIP dans le dossier existant, en remplacant les fichiers.
Conservez le dossier .venv : aucune nouvelle dependance n'est requise.
Votre script de demarrage et le chemin launch.bat restent inchanges.
Double-cliquez sur demo.bat pour tester, quittez la demo puis lancez launch.bat.
Pour une nouvelle installation dans un dossier distinct, executez install.bat d'abord.

MODES D'AFFICHAGE
Clic droit sur le bandeau (meme miniature) ou menu de l'icone de notification,
puis Mode d'affichage :
- Hyper reduit (par defaut a la premiere ouverture V5) : 300 x 10 px logiques,
  quatre segments fixes de 75 px. Rouge urgent, orange action, bleu info,
  et controle vert / orange / rouge. Les trois premieres couleurs sont
  attenuees lorsque leur compteur est a zero (ou inconnu).
- Bandeau texte : le bandeau V4 de 450 x 32 px, ouvert au survol.
- Panneau permanent : le panneau V4, epingle.
Le mode hyper reduit montre seulement le bandeau texte au premier survol
(~210 ms). Bougez ensuite la souris d'au moins 12 px dans ce bandeau puis
survolez-le (~210 ms), ou cliquez sur un compteur ou H, pour voir les mails.
Sans mouvement, il reste en mode texte. En quittant l'ensemble, retour au
mode miniature apres ~840 ms, sauf si le panneau est epingle.
En mode texte V4, le survol ouvre directement le panneau, comme auparavant.
Le panneau garde son animation d'ouverture de 190 ms.

DEPLACEMENT
Glissez la mini-barre ou la zone controle du bandeau texte avec le bouton
gauche ; Alt + glisser fonctionne egalement sur H et les compteurs.
Le dock reste sur le bord superieur de l'ecran principal, sans sortir de
la zone disponible. Sa position horizontale est memorisee. Le menu Recentrer
le replace au milieu. Le panneau peut se decaler aux bords pour rester visible.
Dimensions en pixels logiques Qt (mise a l'echelle Windows appliquee).

DONNEES ET CONTROLE
Aucune modification du cron ni du format JSON V4 n'est necessaire.
La propriete hermes_checked_at doit indiquer la fin d'un controle Hermes
reussi, au format ISO 8601 avec fuseau explicite, meme sans nouveau mail.
Le vert indique une date de controle renseignee et une source lisible,
pas une preuve independante que le cron a ete execute. Rouge : source illisible.
Orange : controle non confirme, date future ou seuil d'anciennete depasse.
Le seuil est desactive par defaut (frequence du cron inconnue).
Pour activer un seuil de 60 minutes : launch.bat --stale-minutes 60
Actualiser relit le fichier local ; cela ne declenche pas le cron.

FICHIERS LOCAUX (conserves depuis V4)
%LOCALAPPDATA%\HermesMailMonitor\important-mails.json
%LOCALAPPDATA%\HermesMailMonitor\dismissed.json
%LOCALAPPDATA%\HermesMailMonitor\ui-config-v4.json (mode, opacite, position)
La demonstration utilise example.json et son propre etat de mails traites
et de preferences. Les donnees ne sont pas envoyees a un serveur par le widget.

LIMITES
Syntaxe verifiee. Tests de logique du survol sans Qt. L'interface graphique,
le glisser-deposer et le rendu Windows n'ont pas ete testes en execution.

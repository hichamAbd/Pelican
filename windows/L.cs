using System.Collections.Generic;
using System.Globalization;

namespace PelicanApp;

/// <summary>Words, in French when Windows is in French and in English otherwise.</summary>
public static class L
{
    public static bool French { get; set; } = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "fr";

    static readonly Dictionary<string, (string En, string Fr)> words = new()
    {
        ["status.ready"] = ("Your iPhones can send files", "Vos iPhone peuvent envoyer des fichiers"),
        ["status.nophone"] = ("No iPhone paired yet", "Aucun iPhone associé pour l'instant"),
        ["status.off"] = ("Not receiving yet", "Pas encore de réception"),
        ["status.offline"] = ("The port is closed: nothing can arrive", "Le port est fermé : rien ne peut arriver"),
        ["state.ready"] = ("Ready", "Prêt"),
        ["state.offline"] = ("Offline", "Hors ligne"),
        ["state.switch"] = ("Open or close Pelican's port", "Ouvrir ou fermer le port de Pelican"),
        ["state.notkept"] = ("Done, but another program is blocking Pelican's settings: this choice may be forgotten at the next start.", "C'est fait, mais un autre programme bloque les réglages de Pelican : ce choix risque d'être oublié au prochain démarrage."),
        ["tray.offline"] = ("Go offline", "Passer hors ligne"),
        ["tray.ready"] = ("Get ready to receive", "Se remettre en ligne"),
        ["status.port"] = ("Another program is using Pelican's place on the network (port 48620). Close it, then switch Pelican back on.", "Un autre programme occupe la place de Pelican sur le réseau (port 48620). Fermez-le, puis remettez Pelican en ligne."),
        ["status.renamed"] = ("This PC's name has changed, so iPhones can't find it. Give it back the name “{0}”.", "Le nom de ce PC a changé, les iPhone ne le trouvent donc plus. Redonnez-lui le nom « {0} »."),
        ["received"] = ("Received files", "Fichiers reçus"),
        ["received.empty"] = ("Files you send from an iPhone land here.", "Les fichiers envoyés depuis un iPhone arrivent ici."),
        ["receiving"] = ("Receiving", "Réception"),
        ["openfolder"] = ("Open the folder", "Ouvrir le dossier"),
        ["open"] = ("Open", "Ouvrir"),
        ["show"] = ("Show in folder", "Afficher dans le dossier"),
        ["recycle"] = ("Move to the Recycle Bin", "Mettre à la Corbeille"),
        ["missing"] = ("This file has been moved or deleted.", "Ce fichier a été déplacé ou supprimé."),
        ["phones"] = ("iPhones", "iPhone associés"),
        ["phones.empty"] = ("Pair an iPhone to start receiving.", "Associez un iPhone pour commencer."),
        ["phone.never"] = ("Nothing sent yet", "Rien envoyé pour l'instant"),
        ["phone.last"] = ("Last file {0}", "Dernier fichier {0}"),
        ["phone.add"] = ("Add an iPhone", "Ajouter un iPhone"),
        ["phone.remove"] = ("Remove", "Retirer"),
        ["phone.remove.ask"] = ("Remove “{0}”? It won't be able to send files to this PC any more.", "Retirer « {0} » ? Il ne pourra plus envoyer de fichiers à ce PC."),
        ["pair.title"] = ("Add an iPhone", "Ajouter un iPhone"),
        ["pair.scan"] = ("Scan this with the iPhone's camera", "Scannez ceci avec l'appareil photo de l'iPhone"),
        ["pair.scan.why"] = ("It opens a page that guides you through the setup. It also carries this PC's certificate, so nobody can swap it on the way.", "Une page s'ouvre et vous guide. Le code contient aussi le certificat de ce PC : personne ne peut le remplacer en route."),
        ["pair.name"] = ("Name of this iPhone", "Nom de cet iPhone"),
        ["pair.code"] = ("Code to type on the iPhone", "Code à saisir sur l'iPhone"),
        ["pair.code.why"] = ("The Shortcut asks for it the first time you send something.", "Le raccourci le demande au premier envoi."),
        ["pair.left"] = ("Changes in {0}", "Change dans {0}"),
        ["pair.closed"] = ("Too many wrong codes. Close this and start again.", "Trop de codes erronés. Fermez et recommencez."),
        ["pair.done"] = ("“{0}” is paired.", "« {0} » est associé."),
        ["close"] = ("Close", "Fermer"),
        ["setup.title"] = ("Set up Pelican on this PC", "Installer Pelican sur ce PC"),
        ["setup.text"] = ("Pelican will move into your apps, start quietly with Windows, and ask Windows for permission to receive files from the network you're connected to.", "Pelican va rejoindre vos applications, démarrer discrètement avec Windows et demander à Windows le droit de recevoir des fichiers du réseau auquel vous êtes connecté."),
        ["setup.go"] = ("Set up", "Installer"),
        ["setup.net.title"] = ("Pelican can't receive files yet", "Pelican ne peut pas encore recevoir de fichiers"),
        ["setup.net.text"] = ("Windows needs your permission to let files in from your network.", "Windows a besoin de votre accord pour laisser entrer les fichiers venant de votre réseau."),
        ["setup.net.go"] = ("Give permission", "Donner l'accord"),
        ["setup.failed"] = ("Setup didn't finish: {0}", "L'installation n'a pas abouti : {0}"),
        ["setup.again.title"] = ("Update Pelican on this PC", "Mettre à jour Pelican sur ce PC"),
        ["setup.again.text"] = ("Pelican is already on this PC. This replaces it with the version you just opened, and keeps your iPhones and settings.", "Pelican est déjà sur ce PC. Ceci le remplace par la version que vous venez d'ouvrir, en gardant vos iPhone et vos réglages."),
        ["setup.again.go"] = ("Update", "Mettre à jour"),
        ["notsaved"] = ("Another program is blocking Pelican's settings. Nothing was removed; try again.", "Un autre programme bloque les réglages de Pelican. Rien n'a été retiré ; réessayez."),
        ["settings"] = ("Settings", "Réglages"),
        ["set.folder"] = ("Where files are saved", "Où sont rangés les fichiers"),
        ["set.folder.no"] = ("Pelican can't save there. Choose another folder.", "Pelican ne peut pas enregistrer là. Choisissez un autre dossier."),
        ["set.change"] = ("Change", "Changer"),
        ["set.startup"] = ("Start with Windows", "Démarrer avec Windows"),
        ["set.startup.why"] = ("Quietly, near the clock, ready or offline as you left it.", "Discrètement, près de l'horloge, prêt ou hors ligne comme vous l'avez laissé."),
        ["set.version"] = ("Version {0}", "Version {0}"),
        ["set.check"] = ("Check for updates", "Rechercher une mise à jour"),
        ["set.check.why"] = ("Pelican only looks when you ask.", "Pelican ne vérifie que si vous le demandez."),
        ["set.checking"] = ("Looking…", "Recherche…"),
        ["set.latest"] = ("You have the latest version.", "Vous avez la dernière version."),
        ["set.newer"] = ("Version {0} is available. {1}", "La version {0} est disponible. {1}"),
        ["set.update"] = ("Update", "Mettre à jour"),
        ["set.downloading"] = ("Downloading: {0} %", "Téléchargement : {0} %"),
        ["set.offline"] = ("No connection to GitHub. Try again later.", "Pas de connexion à GitHub. Réessayez plus tard."),
        ["set.failed"] = ("The update didn't go through. Nothing has changed; try again later.", "La mise à jour n'a pas abouti. Rien n'a changé ; réessayez plus tard."),
        ["set.remove"] = ("Remove Pelican", "Retirer Pelican"),
        ["set.remove.why"] = ("Your received files stay on the PC.", "Les fichiers reçus restent sur le PC."),
        ["set.remove.refused"] = ("Windows needs your OK to take back the network permission. Nothing was removed.", "Windows a besoin de votre accord pour retirer l'autorisation réseau. Rien n'a été retiré."),
        ["set.remove.go"] = ("Uninstall", "Désinstaller"),
        ["set.remove.ask"] = ("Remove Pelican from this PC, with its paired iPhones?\n\nYour received files stay in {0}.\n\nOn each iPhone, also delete the Shortcut, and the Pelican profile in Settings, General, VPN & Device Management.", "Retirer Pelican de ce PC, avec ses iPhone associés ?\n\nLes fichiers reçus restent dans {0}.\n\nSur chaque iPhone, supprimez aussi le raccourci, et le profil Pelican dans Réglages, Général, VPN et gestion de l'appareil."),
        ["tray.open"] = ("Open Pelican", "Ouvrir Pelican"),
        ["tray.quit"] = ("Quit", "Quitter"),
        ["note.one"] = ("From {0}", "Depuis {0}"),
        ["note.many"] = ("{0} files received", "{0} fichiers reçus"),
        ["file.untitled"] = ("File", "Fichier"),
        ["phone.badcode"] = ("Wrong or expired code. Look at the code shown on your PC and try again.", "Code erroné ou expiré. Regardez le code affiché sur votre PC et recommencez."),
        ["phone.unpaired"] = ("This iPhone isn't paired with the PC.", "Cet iPhone n'est pas associé au PC."),
        ["phone.failed"] = ("The PC couldn't save the file. Check its free space.", "Le PC n'a pas pu enregistrer le fichier. Vérifiez l'espace libre."),
        ["phone.nofile"] = ("No file reached the PC.", "Aucun fichier n'est arrivé sur le PC."),
        ["phone.landed1"] = ("“{0}” is on your PC.", "« {0} » est sur votre PC."),
        ["phone.landedN"] = ("{0} files are on your PC.", "{0} fichiers sont sur votre PC."),
    };

    public static string T(string key, params object[] args)
    {
        var (en, fr) = words[key];
        return args.Length == 0 ? (French ? fr : en) : string.Format(CultureInfo.CurrentCulture, French ? fr : en, args);
    }

    public static string Size(long bytes)
    {
        string[] units = French ? new[] { "o", "Ko", "Mo", "Go" } : new[] { "B", "KB", "MB", "GB" };
        double v = bytes; int u = 0;
        while (v >= 1000 && u < units.Length - 1) { v /= 1000; u++; }
        return v.ToString(u == 0 || v >= 100 ? "0" : "0.#", CultureInfo.CurrentCulture) + " " + units[u];
    }

    public static string When(System.DateTime t) => t.Date == System.DateTime.Today ? t.ToString("t") : t.ToString("d");
}

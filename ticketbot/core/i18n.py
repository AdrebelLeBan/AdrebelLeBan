"""Built-in translations.

Every text a member can see inside a ticket is translated. Each guild can override any
key for any language from the dashboard (settings["messages_i18n"][lang][key]).
To add a language: add an entry to LANGUAGES and a dict to STRINGS (missing keys fall back to French).
"""
from __future__ import annotations

from typing import Optional

from .utils import fmt

LANGUAGES: dict[str, tuple[str, str]] = {
    "fr": ("🇫🇷", "Français"),
    "en": ("🇬🇧", "English"),
    "es": ("🇪🇸", "Español"),
    "de": ("🇩🇪", "Deutsch"),
    "it": ("🇮🇹", "Italiano"),
    "pt": ("🇵🇹", "Português"),
}
# Stable order: the index is stored in button custom_ids (tkb:open:<type>:<lang index>)
LANG_CODES: list[str] = list(LANGUAGES)
FALLBACK = "fr"

# Keys editable as "messages" in the dashboard (the others are listed under "Interface")
MESSAGE_KEYS = (
    "welcome", "claimed", "unclaimed", "close_request", "close_request_denied", "blacklisted",
    "limit_reached", "missing_role", "opened_ephemeral", "dm_close", "dm_blacklist", "dm_unblacklist",
    "inactivity_warning", "rating_prompt", "rating_thanks",
)

MESSAGE_LABELS: dict[str, tuple[str, str]] = {
    "welcome": ("Message d'accueil", "{user} {type} {number} {guild}"),
    "claimed": ("Ticket claim", "{staff} {user} {number}"),
    "unclaimed": ("Ticket unclaim", "{staff} {user}"),
    "close_request": ("Proposition de fermeture (/closerequest, staff → membre)", "{staff} {user} {reason}"),
    "close_request_denied": ("Fermeture refusée par le membre", "{user}"),
    "blacklisted": ("Membre blacklisté qui tente d'ouvrir", "{reason} {expires}"),
    "limit_reached": ("Limite de tickets atteinte", "{max} {channels}"),
    "missing_role": ("Rôle requis manquant", ""),
    "opened_ephemeral": ("Confirmation d'ouverture", "{channel}"),
    "dm_close": ("MP de fermeture (avec transcription)", "{number} {type} {guild} {staff} {reason}"),
    "dm_blacklist": ("MP de blacklist", "{guild} {reason} {expires}"),
    "dm_unblacklist": ("MP de fin de blacklist", "{guild}"),
    "inactivity_warning": ("Avertissement d'inactivité", "{user} {when}"),
    "rating_prompt": ("Demande d'avis", "{number}"),
    "rating_thanks": ("Remerciement avis", "{rating}"),
}

STRINGS: dict[str, dict[str, str]] = {
    # ------------------------------------------------------------------ FRANÇAIS
    "fr": {
        "welcome": "Bonjour {user} 👋\nMerci d'avoir ouvert un ticket **{type}**. Un membre de l'équipe va te répondre au plus vite.\nExplique ta demande le plus précisément possible (captures d'écran bienvenues).",
        "claimed": "🙋 Ce ticket est désormais pris en charge par {staff}.",
        "unclaimed": "↩️ {staff} ne prend plus en charge ce ticket. Il est de nouveau disponible.",
        "close_request": "📨 {staff} propose de fermer ce ticket.\n**Raison :** {reason}\n{user}, tu peux **valider** la fermeture ou la **refuser** avec les boutons ci-dessous.",
        "close_request_denied": "❌ {user} a refusé la fermeture : ce ticket reste ouvert.",
        "blacklisted": "⛔ Tu ne peux pas ouvrir de ticket : tu es blacklisté du support.\n**Raison :** {reason}\n**Expiration :** {expires}",
        "limit_reached": "⚠️ Tu as atteint la limite de **{max}** ticket(s) ouvert(s) : {channels}",
        "missing_role": "🔒 Tu n'as pas le rôle requis pour ouvrir ce type de ticket.",
        "opened_ephemeral": "✅ Ton ticket a été créé : {channel}",
        "dm_close": "Ton ticket **#{number}** ({type}) sur **{guild}** a été fermé par {staff}.\n**Raison :** {reason}\nLa transcription complète de la conversation est jointe à ce message.",
        "dm_blacklist": "⛔ Tu as été blacklisté du système de tickets de **{guild}**.\n**Raison :** {reason}\n**Expiration :** {expires}",
        "dm_unblacklist": "✅ Tu n'es plus blacklisté du système de tickets de **{guild}**.",
        "inactivity_warning": "⏰ {user}, ce ticket est inactif depuis un moment. Sans réponse de ta part, il sera fermé automatiquement {when}.",
        "rating_prompt": "Comment évalues-tu l'aide reçue pour le ticket **#{number}** ?",
        "rating_thanks": "Merci pour ton retour ! ⭐ {rating}/5",
        "btn_claim": "Prendre en charge", "btn_unclaim": "Libérer", "btn_close": "Fermer",
        "btn_close_request": "Proposer la fermeture", "btn_accept_close": "Valider et fermer", "btn_deny_close": "Refuser",
        "ticket_footer": "Seul le staff peut fermer un ticket ou en proposer la fermeture. Quand tu as terminé, préviens-le !",
        "opened_by": "Ouvert par", "claimed_by": "Pris en charge par", "nobody": "*Personne pour l'instant*",
        "priority": "Priorité", "language": "Langue",
        "prio_low": "Basse", "prio_normal": "Normale", "prio_high": "Haute", "prio_urgent": "Urgente",
        "close_request_title": "Demande de fermeture",
        "close_request_footer": "Proposée par {staff} • seul le membre du ticket peut répondre",
        "close_validated": "Fermeture validée par {user}.",
        "modal_ticket_title": "Ticket — {type}", "modal_close_title": "Fermer le ticket #{number}",
        "modal_close_label": "Raison de la fermeture", "modal_close_placeholder": "Ex : Problème résolu",
        "modal_creq_title": "Demande de fermeture", "modal_creq_label": "Pourquoi fermer ce ticket ?",
        "modal_creq_placeholder": "Ex : Ta demande est traitée",
        "err_only_staff_close": "Seul le staff peut fermer un ticket. Quand tu as terminé, préviens-le dans le salon : il te proposera de le fermer.",
        "err_not_participant": "Tu ne fais pas partie de ce ticket.",
        "err_creq_disabled": "Les demandes de fermeture sont désactivées.",
        "err_type_gone": "Ce type de ticket n'existe plus.",
        "err_not_your_ticket": "Ce ticket ne t'appartient pas.", "err_already_rated": "Tu as déjà donné ton avis.",
        "reopened_title": "🔓 Ticket réouvert", "reopened": "{user}, ton ticket a été réouvert par {staff}.",
        "dm_title": "📁 Ticket fermé — {guild}", "dm_download": "Télécharge le fichier puis ouvre-le dans ton navigateur.",
        "rating_title": "⭐ Ton avis compte",
        "choose_language": "Choisis ta langue",
        "participant_added": "➕ {user} a été ajouté au ticket par {staff}.",
        "participant_removed": "➖ {user} a été retiré du ticket par {staff}.",
        "ticket_moved": "📦 Ticket déplacé vers **{type}** par {staff}.",
        "ticket_transferred": "🔁 Ticket transféré à {user} par {staff}.",
        "priority_set": "Priorité définie sur **{priority}**.",
        "language_set": "🌐 Langue du ticket : **{language}**",
        "none": "Aucune", "system": "le système",
        "auto_close_reason": "Fermeture automatique (inactivité)",
        "tr_opened": "Ouvert le", "tr_closed": "Fermé le", "tr_messages": "messages",
        "tr_generated": "Transcription générée automatiquement",
        "auto_translation": "Traduction automatique",
        "permanent": "Définitive",
        "close_accepted_reason": "Fermeture acceptée par le membre",
        "err_creq_owner_only": "Seul le membre qui a ouvert le ticket peut répondre à cette demande.",
        "err_creq_staff_only": "Seul le staff peut proposer la fermeture d'un ticket.",
        "roblox_member": "✅ {name} est dans le groupe {group} — rôle : **{role}**",
        "roblox_not_member": "❌ {name} n'est **pas** dans le groupe {group}",
        "roblox_not_found": "⚠️ Pseudo Roblox « {name} » introuvable (utilise le nom d'utilisateur, pas le nom affiché)",
        "roblox_error": "⚠️ Vérification Roblox indisponible pour le moment",
        "btn_roblox": "Revérifier Roblox",
        "roblox_rechecked": "🔄 Vérification Roblox mise à jour.",
        "roblox_wait": "Patiente quelques secondes avant de revérifier.",
    },
    # ------------------------------------------------------------------ ENGLISH
    "en": {
        "welcome": "Hello {user} 👋\nThanks for opening a **{type}** ticket. A team member will answer you as soon as possible.\nPlease describe your request as precisely as you can (screenshots welcome).",
        "claimed": "🙋 This ticket is now handled by {staff}.",
        "unclaimed": "↩️ {staff} is no longer handling this ticket. It is available again.",
        "close_request": "📨 {staff} proposes to close this ticket.\n**Reason:** {reason}\n{user}, you can **confirm** the closing or **decline** it with the buttons below.",
        "close_request_denied": "❌ {user} declined the closing: this ticket stays open.",
        "blacklisted": "⛔ You cannot open a ticket: you are blacklisted from support.\n**Reason:** {reason}\n**Expires:** {expires}",
        "limit_reached": "⚠️ You reached the limit of **{max}** open ticket(s): {channels}",
        "missing_role": "🔒 You don't have the role required to open this type of ticket.",
        "opened_ephemeral": "✅ Your ticket has been created: {channel}",
        "dm_close": "Your ticket **#{number}** ({type}) on **{guild}** was closed by {staff}.\n**Reason:** {reason}\nThe full transcript of the conversation is attached.",
        "dm_blacklist": "⛔ You have been blacklisted from the ticket system of **{guild}**.\n**Reason:** {reason}\n**Expires:** {expires}",
        "dm_unblacklist": "✅ You are no longer blacklisted from the ticket system of **{guild}**.",
        "inactivity_warning": "⏰ {user}, this ticket has been inactive for a while. Without an answer from you, it will be closed automatically {when}.",
        "rating_prompt": "How would you rate the help you received for ticket **#{number}**?",
        "rating_thanks": "Thanks for your feedback! ⭐ {rating}/5",
        "btn_claim": "Claim", "btn_unclaim": "Unclaim", "btn_close": "Close",
        "btn_close_request": "Propose closing", "btn_accept_close": "Confirm and close", "btn_deny_close": "Deny",
        "ticket_footer": "Only staff can close a ticket or propose to close it. When you're done, let them know!",
        "opened_by": "Opened by", "claimed_by": "Handled by", "nobody": "*Nobody yet*",
        "priority": "Priority", "language": "Language",
        "prio_low": "Low", "prio_normal": "Normal", "prio_high": "High", "prio_urgent": "Urgent",
        "close_request_title": "Close request",
        "close_request_footer": "Proposed by {staff} • only the ticket's member can answer",
        "close_validated": "Closing confirmed by {user}.",
        "modal_ticket_title": "Ticket — {type}", "modal_close_title": "Close ticket #{number}",
        "modal_close_label": "Reason for closing", "modal_close_placeholder": "E.g. Issue solved",
        "modal_creq_title": "Close request", "modal_creq_label": "Why close this ticket?",
        "modal_creq_placeholder": "E.g. Your request is handled",
        "err_only_staff_close": "Only staff can close a ticket. When you're done, tell them in the channel: they will propose to close it.",
        "err_not_participant": "You are not part of this ticket.",
        "err_creq_disabled": "Close requests are disabled.",
        "err_type_gone": "This ticket type no longer exists.",
        "err_not_your_ticket": "This ticket isn't yours.", "err_already_rated": "You already rated this ticket.",
        "reopened_title": "🔓 Ticket reopened", "reopened": "{user}, your ticket was reopened by {staff}.",
        "dm_title": "📁 Ticket closed — {guild}", "dm_download": "Download the file and open it in your browser.",
        "rating_title": "⭐ Your opinion matters",
        "choose_language": "Choose your language",
        "participant_added": "➕ {user} was added to the ticket by {staff}.",
        "participant_removed": "➖ {user} was removed from the ticket by {staff}.",
        "ticket_moved": "📦 Ticket moved to **{type}** by {staff}.",
        "ticket_transferred": "🔁 Ticket transferred to {user} by {staff}.",
        "priority_set": "Priority set to **{priority}**.",
        "language_set": "🌐 Ticket language: **{language}**",
        "none": "None", "system": "the system",
        "auto_close_reason": "Automatically closed (inactivity)",
        "tr_opened": "Opened on", "tr_closed": "Closed on", "tr_messages": "messages",
        "tr_generated": "Automatically generated transcript",
        "auto_translation": "Automatic translation",
        "permanent": "Permanent",
        "close_accepted_reason": "Closing accepted by the member",
        "err_creq_owner_only": "Only the member who opened the ticket can answer this request.",
        "err_creq_staff_only": "Only staff can propose to close a ticket.",
        "roblox_member": "✅ {name} is in the group {group} — role: **{role}**",
        "roblox_not_member": "❌ {name} is **not** in the group {group}",
        "roblox_not_found": "⚠️ Roblox username “{name}” not found (use the username, not the display name)",
        "roblox_error": "⚠️ Roblox check unavailable right now",
        "btn_roblox": "Recheck Roblox",
        "roblox_rechecked": "🔄 Roblox check updated.",
        "roblox_wait": "Please wait a few seconds before checking again.",
    },
    # ------------------------------------------------------------------ ESPAÑOL
    "es": {
        "welcome": "Hola {user} 👋\nGracias por abrir un ticket de **{type}**. Un miembro del equipo te responderá lo antes posible.\nDescribe tu solicitud con el mayor detalle posible (las capturas son bienvenidas).",
        "claimed": "🙋 {staff} se encarga ahora de este ticket.",
        "unclaimed": "↩️ {staff} ya no se encarga de este ticket. Vuelve a estar disponible.",
        "close_request": "📨 {staff} propone cerrar este ticket.\n**Motivo:** {reason}\n{user}, puedes **confirmar** el cierre o **rechazarlo** con los botones de abajo.",
        "close_request_denied": "❌ {user} ha rechazado el cierre: este ticket sigue abierto.",
        "blacklisted": "⛔ No puedes abrir un ticket: estás en la lista negra del soporte.\n**Motivo:** {reason}\n**Expira:** {expires}",
        "limit_reached": "⚠️ Has alcanzado el límite de **{max}** ticket(s) abierto(s): {channels}",
        "missing_role": "🔒 No tienes el rol necesario para abrir este tipo de ticket.",
        "opened_ephemeral": "✅ Tu ticket ha sido creado: {channel}",
        "dm_close": "Tu ticket **#{number}** ({type}) en **{guild}** ha sido cerrado por {staff}.\n**Motivo:** {reason}\nLa transcripción completa de la conversación está adjunta.",
        "dm_blacklist": "⛔ Has sido añadido a la lista negra del sistema de tickets de **{guild}**.\n**Motivo:** {reason}\n**Expira:** {expires}",
        "dm_unblacklist": "✅ Ya no estás en la lista negra del sistema de tickets de **{guild}**.",
        "inactivity_warning": "⏰ {user}, este ticket lleva un tiempo inactivo. Si no respondes, se cerrará automáticamente {when}.",
        "rating_prompt": "¿Cómo valoras la ayuda recibida en el ticket **#{number}**?",
        "rating_thanks": "¡Gracias por tu opinión! ⭐ {rating}/5",
        "btn_claim": "Encargarse", "btn_unclaim": "Liberar", "btn_close": "Cerrar",
        "btn_close_request": "Proponer el cierre", "btn_accept_close": "Confirmar y cerrar", "btn_deny_close": "Rechazar",
        "ticket_footer": "Solo el staff puede cerrar un ticket o proponer su cierre. ¡Cuando termines, avísale!",
        "opened_by": "Abierto por", "claimed_by": "Gestionado por", "nobody": "*Nadie por ahora*",
        "priority": "Prioridad", "language": "Idioma",
        "prio_low": "Baja", "prio_normal": "Normal", "prio_high": "Alta", "prio_urgent": "Urgente",
        "close_request_title": "Solicitud de cierre",
        "close_request_footer": "Propuesto por {staff} • solo el miembro del ticket puede responder",
        "close_validated": "Cierre confirmado por {user}.",
        "modal_ticket_title": "Ticket — {type}", "modal_close_title": "Cerrar el ticket #{number}",
        "modal_close_label": "Motivo del cierre", "modal_close_placeholder": "Ej.: Problema resuelto",
        "modal_creq_title": "Solicitud de cierre", "modal_creq_label": "¿Por qué cerrar este ticket?",
        "modal_creq_placeholder": "Ej.: Tu solicitud está resuelta",
        "err_only_staff_close": "Solo el staff puede cerrar un ticket. Cuando termines, avísale en el canal: te propondrá cerrarlo.",
        "err_not_participant": "No formas parte de este ticket.",
        "err_creq_disabled": "Las solicitudes de cierre están desactivadas.",
        "err_type_gone": "Este tipo de ticket ya no existe.",
        "err_not_your_ticket": "Este ticket no es tuyo.", "err_already_rated": "Ya has valorado este ticket.",
        "reopened_title": "🔓 Ticket reabierto", "reopened": "{user}, {staff} ha reabierto tu ticket.",
        "dm_title": "📁 Ticket cerrado — {guild}", "dm_download": "Descarga el archivo y ábrelo en tu navegador.",
        "rating_title": "⭐ Tu opinión cuenta",
        "choose_language": "Elige tu idioma",
        "participant_added": "➕ {staff} ha añadido a {user} al ticket.",
        "participant_removed": "➖ {staff} ha retirado a {user} del ticket.",
        "ticket_moved": "📦 {staff} ha movido el ticket a **{type}**.",
        "ticket_transferred": "🔁 {staff} ha transferido el ticket a {user}.",
        "priority_set": "Prioridad establecida en **{priority}**.",
        "language_set": "🌐 Idioma del ticket: **{language}**",
        "none": "Ninguno", "system": "el sistema",
        "auto_close_reason": "Cierre automático (inactividad)",
        "tr_opened": "Abierto el", "tr_closed": "Cerrado el", "tr_messages": "mensajes",
        "tr_generated": "Transcripción generada automáticamente",
        "auto_translation": "Traducción automática",
        "permanent": "Permanente",
        "close_accepted_reason": "Cierre aceptado por el miembro",
        "err_creq_owner_only": "Solo el miembro que abrió el ticket puede responder a esta solicitud.",
        "err_creq_staff_only": "Solo el staff puede proponer el cierre de un ticket.",
        "roblox_member": "✅ {name} está en el grupo {group} — rol: **{role}**",
        "roblox_not_member": "❌ {name} **no** está en el grupo {group}",
        "roblox_not_found": "⚠️ Usuario de Roblox «{name}» no encontrado (usa el nombre de usuario, no el nombre visible)",
        "roblox_error": "⚠️ Verificación de Roblox no disponible por ahora",
        "btn_roblox": "Verificar Roblox de nuevo",
        "roblox_rechecked": "🔄 Verificación de Roblox actualizada.",
        "roblox_wait": "Espera unos segundos antes de volver a verificar.",
    },
    # ------------------------------------------------------------------ DEUTSCH
    "de": {
        "welcome": "Hallo {user} 👋\nDanke, dass du ein **{type}**-Ticket eröffnet hast. Ein Teammitglied antwortet dir so schnell wie möglich.\nBitte beschreibe dein Anliegen so genau wie möglich (Screenshots sind willkommen).",
        "claimed": "🙋 Dieses Ticket wird jetzt von {staff} bearbeitet.",
        "unclaimed": "↩️ {staff} bearbeitet dieses Ticket nicht mehr. Es ist wieder verfügbar.",
        "close_request": "📨 {staff} schlägt vor, dieses Ticket zu schließen.\n**Grund:** {reason}\n{user}, du kannst die Schließung mit den Buttons unten **bestätigen** oder **ablehnen**.",
        "close_request_denied": "❌ {user} hat die Schließung abgelehnt: Dieses Ticket bleibt offen.",
        "blacklisted": "⛔ Du kannst kein Ticket eröffnen: Du bist vom Support gesperrt.\n**Grund:** {reason}\n**Ablauf:** {expires}",
        "limit_reached": "⚠️ Du hast das Limit von **{max}** offenen Ticket(s) erreicht: {channels}",
        "missing_role": "🔒 Dir fehlt die erforderliche Rolle für diese Ticketart.",
        "opened_ephemeral": "✅ Dein Ticket wurde erstellt: {channel}",
        "dm_close": "Dein Ticket **#{number}** ({type}) auf **{guild}** wurde von {staff} geschlossen.\n**Grund:** {reason}\nDas vollständige Protokoll der Unterhaltung ist angehängt.",
        "dm_blacklist": "⛔ Du wurdest vom Ticketsystem von **{guild}** gesperrt.\n**Grund:** {reason}\n**Ablauf:** {expires}",
        "dm_unblacklist": "✅ Deine Sperre im Ticketsystem von **{guild}** wurde aufgehoben.",
        "inactivity_warning": "⏰ {user}, dieses Ticket ist seit einiger Zeit inaktiv. Ohne Antwort von dir wird es {when} automatisch geschlossen.",
        "rating_prompt": "Wie bewertest du die Hilfe zu Ticket **#{number}**?",
        "rating_thanks": "Danke für dein Feedback! ⭐ {rating}/5",
        "btn_claim": "Übernehmen", "btn_unclaim": "Freigeben", "btn_close": "Schließen",
        "btn_close_request": "Schließung vorschlagen", "btn_accept_close": "Bestätigen und schließen", "btn_deny_close": "Ablehnen",
        "ticket_footer": "Nur das Team kann ein Ticket schließen oder die Schließung vorschlagen. Sag Bescheid, wenn du fertig bist!",
        "opened_by": "Eröffnet von", "claimed_by": "Bearbeitet von", "nobody": "*Noch niemand*",
        "priority": "Priorität", "language": "Sprache",
        "prio_low": "Niedrig", "prio_normal": "Normal", "prio_high": "Hoch", "prio_urgent": "Dringend",
        "close_request_title": "Schließungsanfrage",
        "close_request_footer": "Vorgeschlagen von {staff} • nur das Mitglied des Tickets kann antworten",
        "close_validated": "Schließung bestätigt von {user}.",
        "modal_ticket_title": "Ticket — {type}", "modal_close_title": "Ticket #{number} schließen",
        "modal_close_label": "Grund der Schließung", "modal_close_placeholder": "z. B. Problem gelöst",
        "modal_creq_title": "Schließungsanfrage", "modal_creq_label": "Warum dieses Ticket schließen?",
        "modal_creq_placeholder": "z. B. Deine Anfrage ist erledigt",
        "err_only_staff_close": "Nur das Team kann ein Ticket schließen. Sag im Kanal Bescheid, wenn du fertig bist: Es schlägt dir die Schließung vor.",
        "err_not_participant": "Du bist nicht Teil dieses Tickets.",
        "err_creq_disabled": "Schließungsanfragen sind deaktiviert.",
        "err_type_gone": "Diese Ticketart existiert nicht mehr.",
        "err_not_your_ticket": "Dieses Ticket gehört dir nicht.", "err_already_rated": "Du hast dieses Ticket bereits bewertet.",
        "reopened_title": "🔓 Ticket wieder geöffnet", "reopened": "{user}, dein Ticket wurde von {staff} wieder geöffnet.",
        "dm_title": "📁 Ticket geschlossen — {guild}", "dm_download": "Lade die Datei herunter und öffne sie in deinem Browser.",
        "rating_title": "⭐ Deine Meinung zählt",
        "choose_language": "Wähle deine Sprache",
        "participant_added": "➕ {user} wurde von {staff} zum Ticket hinzugefügt.",
        "participant_removed": "➖ {user} wurde von {staff} aus dem Ticket entfernt.",
        "ticket_moved": "📦 Ticket von {staff} nach **{type}** verschoben.",
        "ticket_transferred": "🔁 Ticket von {staff} an {user} übertragen.",
        "priority_set": "Priorität auf **{priority}** gesetzt.",
        "language_set": "🌐 Ticketsprache: **{language}**",
        "none": "Keiner", "system": "das System",
        "auto_close_reason": "Automatisch geschlossen (Inaktivität)",
        "tr_opened": "Eröffnet am", "tr_closed": "Geschlossen am", "tr_messages": "Nachrichten",
        "tr_generated": "Automatisch erstelltes Protokoll",
        "auto_translation": "Automatische Übersetzung",
        "permanent": "Dauerhaft",
        "close_accepted_reason": "Schließung vom Mitglied akzeptiert",
        "err_creq_owner_only": "Nur das Mitglied, das das Ticket eröffnet hat, kann auf diese Anfrage antworten.",
        "err_creq_staff_only": "Nur das Team kann die Schließung eines Tickets vorschlagen.",
        "roblox_member": "✅ {name} ist in der Gruppe {group} — Rolle: **{role}**",
        "roblox_not_member": "❌ {name} ist **nicht** in der Gruppe {group}",
        "roblox_not_found": "⚠️ Roblox-Name „{name}“ nicht gefunden (nutze den Benutzernamen, nicht den Anzeigenamen)",
        "roblox_error": "⚠️ Roblox-Prüfung momentan nicht verfügbar",
        "btn_roblox": "Roblox erneut prüfen",
        "roblox_rechecked": "🔄 Roblox-Prüfung aktualisiert.",
        "roblox_wait": "Bitte warte einige Sekunden, bevor du erneut prüfst.",
    },
    # ------------------------------------------------------------------ ITALIANO
    "it": {
        "welcome": "Ciao {user} 👋\nGrazie per aver aperto un ticket **{type}**. Un membro del team ti risponderà il prima possibile.\nDescrivi la tua richiesta nel modo più preciso possibile (screenshot benvenuti).",
        "claimed": "🙋 Questo ticket è ora gestito da {staff}.",
        "unclaimed": "↩️ {staff} non gestisce più questo ticket. È di nuovo disponibile.",
        "close_request": "📨 {staff} propone di chiudere questo ticket.\n**Motivo:** {reason}\n{user}, puoi **confermare** la chiusura o **rifiutarla** con i pulsanti qui sotto.",
        "close_request_denied": "❌ {user} ha rifiutato la chiusura: questo ticket resta aperto.",
        "blacklisted": "⛔ Non puoi aprire un ticket: sei nella blacklist del supporto.\n**Motivo:** {reason}\n**Scadenza:** {expires}",
        "limit_reached": "⚠️ Hai raggiunto il limite di **{max}** ticket aperti: {channels}",
        "missing_role": "🔒 Non hai il ruolo necessario per aprire questo tipo di ticket.",
        "opened_ephemeral": "✅ Il tuo ticket è stato creato: {channel}",
        "dm_close": "Il tuo ticket **#{number}** ({type}) su **{guild}** è stato chiuso da {staff}.\n**Motivo:** {reason}\nLa trascrizione completa della conversazione è allegata.",
        "dm_blacklist": "⛔ Sei stato inserito nella blacklist del sistema di ticket di **{guild}**.\n**Motivo:** {reason}\n**Scadenza:** {expires}",
        "dm_unblacklist": "✅ Non sei più nella blacklist del sistema di ticket di **{guild}**.",
        "inactivity_warning": "⏰ {user}, questo ticket è inattivo da un po'. Senza una tua risposta verrà chiuso automaticamente {when}.",
        "rating_prompt": "Come valuti l'aiuto ricevuto per il ticket **#{number}**?",
        "rating_thanks": "Grazie per il tuo feedback! ⭐ {rating}/5",
        "btn_claim": "Prendi in carico", "btn_unclaim": "Rilascia", "btn_close": "Chiudi",
        "btn_close_request": "Proponi la chiusura", "btn_accept_close": "Conferma e chiudi", "btn_deny_close": "Rifiuta",
        "ticket_footer": "Solo lo staff può chiudere un ticket o proporne la chiusura. Quando hai finito, avvisalo!",
        "opened_by": "Aperto da", "claimed_by": "Gestito da", "nobody": "*Ancora nessuno*",
        "priority": "Priorità", "language": "Lingua",
        "prio_low": "Bassa", "prio_normal": "Normale", "prio_high": "Alta", "prio_urgent": "Urgente",
        "close_request_title": "Richiesta di chiusura",
        "close_request_footer": "Proposta da {staff} • solo il membro del ticket può rispondere",
        "close_validated": "Chiusura confermata da {user}.",
        "modal_ticket_title": "Ticket — {type}", "modal_close_title": "Chiudi il ticket #{number}",
        "modal_close_label": "Motivo della chiusura", "modal_close_placeholder": "Es.: Problema risolto",
        "modal_creq_title": "Richiesta di chiusura", "modal_creq_label": "Perché chiudere questo ticket?",
        "modal_creq_placeholder": "Es.: La tua richiesta è stata gestita",
        "err_only_staff_close": "Solo lo staff può chiudere un ticket. Quando hai finito, avvisalo nel canale: ti proporrà di chiuderlo.",
        "err_not_participant": "Non fai parte di questo ticket.",
        "err_creq_disabled": "Le richieste di chiusura sono disattivate.",
        "err_type_gone": "Questo tipo di ticket non esiste più.",
        "err_not_your_ticket": "Questo ticket non è tuo.", "err_already_rated": "Hai già valutato questo ticket.",
        "reopened_title": "🔓 Ticket riaperto", "reopened": "{user}, il tuo ticket è stato riaperto da {staff}.",
        "dm_title": "📁 Ticket chiuso — {guild}", "dm_download": "Scarica il file e aprilo nel tuo browser.",
        "rating_title": "⭐ La tua opinione conta",
        "choose_language": "Scegli la tua lingua",
        "participant_added": "➕ {user} è stato aggiunto al ticket da {staff}.",
        "participant_removed": "➖ {user} è stato rimosso dal ticket da {staff}.",
        "ticket_moved": "📦 Ticket spostato in **{type}** da {staff}.",
        "ticket_transferred": "🔁 Ticket trasferito a {user} da {staff}.",
        "priority_set": "Priorità impostata su **{priority}**.",
        "language_set": "🌐 Lingua del ticket: **{language}**",
        "none": "Nessuno", "system": "il sistema",
        "auto_close_reason": "Chiusura automatica (inattività)",
        "tr_opened": "Aperto il", "tr_closed": "Chiuso il", "tr_messages": "messaggi",
        "tr_generated": "Trascrizione generata automaticamente",
        "auto_translation": "Traduzione automatica",
        "permanent": "Permanente",
        "close_accepted_reason": "Chiusura accettata dal membro",
        "err_creq_owner_only": "Solo il membro che ha aperto il ticket può rispondere a questa richiesta.",
        "err_creq_staff_only": "Solo lo staff può proporre la chiusura di un ticket.",
        "roblox_member": "✅ {name} è nel gruppo {group} — ruolo: **{role}**",
        "roblox_not_member": "❌ {name} **non** è nel gruppo {group}",
        "roblox_not_found": "⚠️ Nome Roblox «{name}» non trovato (usa il nome utente, non il nome visualizzato)",
        "roblox_error": "⚠️ Verifica Roblox non disponibile al momento",
        "btn_roblox": "Ricontrolla Roblox",
        "roblox_rechecked": "🔄 Verifica Roblox aggiornata.",
        "roblox_wait": "Attendi qualche secondo prima di ricontrollare.",
    },
    # ------------------------------------------------------------------ PORTUGUÊS
    "pt": {
        "welcome": "Olá {user} 👋\nObrigado por abrir um ticket de **{type}**. Um membro da equipe vai te responder o mais rápido possível.\nDescreva seu pedido com o máximo de detalhes (capturas de tela são bem-vindas).",
        "claimed": "🙋 Este ticket agora está sendo atendido por {staff}.",
        "unclaimed": "↩️ {staff} não está mais atendendo este ticket. Ele está disponível novamente.",
        "close_request": "📨 {staff} propõe fechar este ticket.\n**Motivo:** {reason}\n{user}, você pode **confirmar** o fechamento ou **recusá-lo** com os botões abaixo.",
        "close_request_denied": "❌ {user} recusou o fechamento: este ticket continua aberto.",
        "blacklisted": "⛔ Você não pode abrir um ticket: você está na lista negra do suporte.\n**Motivo:** {reason}\n**Expira:** {expires}",
        "limit_reached": "⚠️ Você atingiu o limite de **{max}** ticket(s) aberto(s): {channels}",
        "missing_role": "🔒 Você não tem o cargo necessário para abrir este tipo de ticket.",
        "opened_ephemeral": "✅ Seu ticket foi criado: {channel}",
        "dm_close": "Seu ticket **#{number}** ({type}) em **{guild}** foi fechado por {staff}.\n**Motivo:** {reason}\nA transcrição completa da conversa está anexada.",
        "dm_blacklist": "⛔ Você foi colocado na lista negra do sistema de tickets de **{guild}**.\n**Motivo:** {reason}\n**Expira:** {expires}",
        "dm_unblacklist": "✅ Você não está mais na lista negra do sistema de tickets de **{guild}**.",
        "inactivity_warning": "⏰ {user}, este ticket está inativo há algum tempo. Sem resposta sua, ele será fechado automaticamente {when}.",
        "rating_prompt": "Como você avalia a ajuda recebida no ticket **#{number}**?",
        "rating_thanks": "Obrigado pelo seu feedback! ⭐ {rating}/5",
        "btn_claim": "Assumir", "btn_unclaim": "Liberar", "btn_close": "Fechar",
        "btn_close_request": "Propor o fechamento", "btn_accept_close": "Confirmar e fechar", "btn_deny_close": "Recusar",
        "ticket_footer": "Apenas a equipe pode fechar um ticket ou propor o fechamento. Quando terminar, avise!",
        "opened_by": "Aberto por", "claimed_by": "Atendido por", "nobody": "*Ninguém ainda*",
        "priority": "Prioridade", "language": "Idioma",
        "prio_low": "Baixa", "prio_normal": "Normal", "prio_high": "Alta", "prio_urgent": "Urgente",
        "close_request_title": "Pedido de fechamento",
        "close_request_footer": "Proposto por {staff} • apenas o membro do ticket pode responder",
        "close_validated": "Fechamento confirmado por {user}.",
        "modal_ticket_title": "Ticket — {type}", "modal_close_title": "Fechar o ticket #{number}",
        "modal_close_label": "Motivo do fechamento", "modal_close_placeholder": "Ex.: Problema resolvido",
        "modal_creq_title": "Pedido de fechamento", "modal_creq_label": "Por que fechar este ticket?",
        "modal_creq_placeholder": "Ex.: Seu pedido foi resolvido",
        "err_only_staff_close": "Apenas a equipe pode fechar um ticket. Quando terminar, avise no canal: ela vai propor fechá-lo.",
        "err_not_participant": "Você não faz parte deste ticket.",
        "err_creq_disabled": "Os pedidos de fechamento estão desativados.",
        "err_type_gone": "Este tipo de ticket não existe mais.",
        "err_not_your_ticket": "Este ticket não é seu.", "err_already_rated": "Você já avaliou este ticket.",
        "reopened_title": "🔓 Ticket reaberto", "reopened": "{user}, seu ticket foi reaberto por {staff}.",
        "dm_title": "📁 Ticket fechado — {guild}", "dm_download": "Baixe o arquivo e abra-o no seu navegador.",
        "rating_title": "⭐ Sua opinião importa",
        "choose_language": "Escolha seu idioma",
        "participant_added": "➕ {user} foi adicionado ao ticket por {staff}.",
        "participant_removed": "➖ {user} foi removido do ticket por {staff}.",
        "ticket_moved": "📦 Ticket movido para **{type}** por {staff}.",
        "ticket_transferred": "🔁 Ticket transferido para {user} por {staff}.",
        "priority_set": "Prioridade definida como **{priority}**.",
        "language_set": "🌐 Idioma do ticket: **{language}**",
        "none": "Nenhum", "system": "o sistema",
        "auto_close_reason": "Fechamento automático (inatividade)",
        "tr_opened": "Aberto em", "tr_closed": "Fechado em", "tr_messages": "mensagens",
        "tr_generated": "Transcrição gerada automaticamente",
        "auto_translation": "Tradução automática",
        "permanent": "Permanente",
        "close_accepted_reason": "Fechamento aceito pelo membro",
        "err_creq_owner_only": "Apenas o membro que abriu o ticket pode responder a este pedido.",
        "err_creq_staff_only": "Apenas a equipe pode propor o fechamento de um ticket.",
        "roblox_member": "✅ {name} está no grupo {group} — cargo: **{role}**",
        "roblox_not_member": "❌ {name} **não** está no grupo {group}",
        "roblox_not_found": "⚠️ Usuário Roblox “{name}” não encontrado (use o nome de usuário, não o nome de exibição)",
        "roblox_error": "⚠️ Verificação do Roblox indisponível no momento",
        "btn_roblox": "Verificar Roblox novamente",
        "roblox_rechecked": "🔄 Verificação do Roblox atualizada.",
        "roblox_wait": "Aguarde alguns segundos antes de verificar novamente.",
    },
}

ALL_KEYS: tuple[str, ...] = tuple(STRINGS[FALLBACK])
UI_KEYS: tuple[str, ...] = tuple(k for k in ALL_KEYS if k not in MESSAGE_KEYS)


def default(lang: str, key: str) -> str:
    return STRINGS.get(lang, {}).get(key) or STRINGS[FALLBACK].get(key, key)


def t(settings: dict, lang: Optional[str], key: str, **values) -> str:
    """Translated text for a guild: custom override > built-in language > French."""
    lang = lang if lang in LANGUAGES else settings.get("default_language", FALLBACK)
    custom = (settings.get("messages_i18n") or {}).get(lang, {}).get(key)
    return fmt(custom or default(lang, key), **values)


def label(lang: Optional[str]) -> str:
    flag, name = LANGUAGES.get(lang or FALLBACK, LANGUAGES[FALLBACK])
    return f"{flag} {name}"


def resolve(settings: dict, requested: Optional[str] = None, locale: Optional[str] = None) -> str:
    """Pick the ticket language: explicit choice > Discord client locale (if enabled) > guild default."""
    enabled = settings.get("languages") or [settings.get("default_language", FALLBACK)]
    if requested in enabled:
        return requested
    if locale and settings.get("auto_detect_language", True):
        code = str(locale).split("-")[0].lower()
        if code in enabled:
            return code
    return settings.get("default_language", FALLBACK)


def code_of(index: Optional[int]) -> Optional[str]:
    return LANG_CODES[index] if index is not None and 0 <= index < len(LANG_CODES) else None


def index_of(code: str) -> int:
    return LANG_CODES.index(code) if code in LANG_CODES else 0


def localize_type(ttype: Optional[dict], lang: Optional[str]) -> Optional[dict]:
    """Copy of a ticket type with its translated fields for `lang` (empty fields fall back)."""
    if not ttype:
        return ttype
    tr = (ttype.get("translations") or {}).get(lang or "", {})
    if not tr:
        return ttype
    out = dict(ttype)
    for key in ("name", "description", "welcome_message"):
        if tr.get(key):
            out[key] = tr[key]
    questions = []
    for i, q in enumerate(ttype.get("questions") or []):
        tq = (tr.get("questions") or [])
        tq = tq[i] if i < len(tq) else {}
        merged = {**q, **{k: v for k, v in tq.items() if v and k in ("label", "placeholder")}}
        options = tq.get("options")
        if options and len(options) == len(q.get("options") or []):   # a dropdown's choices, same order
            merged["options"] = list(options)
        questions.append(merged)
    out["questions"] = questions
    return out


def localize_panel(panel: dict, lang: Optional[str]) -> dict:
    tr = (panel.get("translations") or {}).get(lang or "", {})
    return {**panel, **{k: v for k, v in tr.items() if v and k in ("title", "description", "placeholder", "footer")}}

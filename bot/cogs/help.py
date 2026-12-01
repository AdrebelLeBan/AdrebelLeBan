import discord
from discord.ext import commands
from discord import app_commands
from bot.core.embeds import EmbedBuilder


HELP_PAGES = {
    "🔨 Modération": {
        "color": 0xE74C3C,
        "commands": [
            ("`warn`", "Avertir un membre"),
            ("`kick`", "Expulser un membre"),
            ("`ban`", "Bannir un membre"),
            ("`tempban`", "Bannir temporairement"),
            ("`unban`", "Débannir un utilisateur"),
            ("`banlist`", "Liste des bannissements"),
            ("`mute`", "Muter (timeout) un membre"),
            ("`tempmute`", "Muter temporairement"),
            ("`unmute`", "Démuter un membre"),
            ("`unmuteall`", "Démuter tout le monde"),
            ("`cmute`", "Muter dans le salon actuel"),
            ("`uncmute`", "Démuter dans le salon"),
            ("`mutelist`", "Liste des membres mutés"),
            ("`nick`", "Changer le pseudo"),
            ("`derank`", "Retirer tous les rôles"),
            ("`addrole`", "Ajouter un rôle"),
            ("`delrole`", "Retirer un rôle"),
            ("`lock`", "Verrouiller un salon"),
            ("`unlock`", "Déverrouiller un salon"),
            ("`hide`", "Cacher un salon"),
            ("`unhide`", "Révéler un salon"),
            ("`lockname`", "Verrouiller le nom du salon"),
            ("`unlockname`", "Déverrouiller le nom"),
            ("`clear`", "Supprimer des messages"),
            ("`note`", "Ajouter une note privée"),
            ("`notes`", "Voir les notes d'un membre"),
            ("`sanctions`", "Historique des sanctions"),
            ("`sanction`", "Appliquer une sanction"),
        ],
    },
    "🛡️ Anti-Raid": {
        "color": 0x8E44AD,
        "commands": [
            ("`antiraid enable`", "Activer l'anti-raid"),
            ("`antiraid disable`", "Désactiver l'anti-raid"),
            ("`antiraid lockdown`", "Mode lockdown [on/off]"),
            ("`antiraid config`", "Configurer un paramètre"),
            ("`antiraid status`", "Voir la configuration"),
        ],
    },
    "➕ Anti-Spam": {
        "color": 0xF39C12,
        "commands": [
            ("`antispam enable`", "Activer l'antispam"),
            ("`antispam disable`", "Désactiver l'antispam"),
            ("`antispam config`", "Configurer un paramètre"),
            ("`antispam ignore-channel`", "Ignorer un salon"),
            ("`antispam ignore-role`", "Ignorer un rôle"),
            ("`antispam status`", "Voir la configuration"),
        ],
    },
    "📋 Logs": {
        "color": 0x1ABC9C,
        "commands": [
            ("`logs setup`", "Créer la catégorie + tous les salons de logs"),
            ("`logs set`", "Définir le salon d'une catégorie de logs"),
            ("`logs disable`", "Désactiver une catégorie de logs"),
            ("`logs status`", "Voir la configuration des logs"),
            ("`logs ignore`", "Ignorer / ré-écouter un salon"),
            ("`logs default`", "Salon des sanctions de modération"),
            ("`internallogs set`", "Salon de logs internes"),
            ("`automod status`", "Voir l'AutoMod Discord"),
            ("`automod enable`", "Activer l'AutoMod"),
            ("`automod disable`", "Désactiver l'AutoMod"),
        ],
    },
    "🎫 Tickets": {
        "color": 0x3498DB,
        "commands": [
            ("`ticket create-panel`", "Créer un panel de tickets"),
            ("`ticket close`", "Fermer le ticket"),
            ("`ticket add`", "Ajouter un utilisateur"),
            ("`ticket remove`", "Retirer un utilisateur"),
            ("`ticket rename`", "Renommer le ticket"),
            ("`ticket transcript`", "Exporter la transcription"),
        ],
    },
    "🔧 Commandes Perso": {
        "color": 0x95A5A6,
        "commands": [
            ("`cc create`", "Créer une commande custom"),
            ("`cc edit`", "Modifier une commande"),
            ("`cc delete`", "Supprimer une commande"),
            ("`cc list`", "Lister les commandes"),
        ],
    },
    "🎙️ TempVoc": {
        "color": 0x9B59B6,
        "commands": [
            ("`tempvoc panel`", "Créer un panel vocal"),
            ("`vc rename`", "Renommer votre salon"),
            ("`vc public`", "Rendre le salon public"),
            ("`vc private`", "Rendre le salon privé"),
            ("`vc add`", "Ajouter un utilisateur"),
            ("`vc remove`", "Retirer un utilisateur"),
            ("`vc kick`", "Expulser du salon"),
            ("`vc limit`", "Définir la limite"),
            ("`vc reset`", "Réinitialiser le salon"),
        ],
    },
    "📈 Compteurs & Niveaux": {
        "color": 0x2ECC71,
        "commands": [
            ("`counter create`", "Créer un compteur"),
            ("`counter delete`", "Supprimer un compteur"),
            ("`counter list`", "Lister les compteurs"),
            ("`level`", "Voir son niveau / XP"),
            ("`leaderboard`", "Classement XP"),
            ("`setxp`", "Définir l'XP d'un membre"),
            ("`resetxp`", "Réinitialiser l'XP"),
            ("`levelreward add`", "Ajouter une récompense"),
            ("`levelreward list`", "Voir les récompenses"),
            ("`levelconfig xp_rate`", "Taux d'XP"),
            ("`levelconfig cooldown`", "Cooldown XP"),
        ],
    },
    "🎉 Giveaways & Invitations": {
        "color": 0xF1C40F,
        "commands": [
            ("`giveaway create`", "Créer un giveaway"),
            ("`giveaway end`", "Terminer de force"),
            ("`giveaway reroll`", "Relancer les gagnants"),
            ("`giveaway delete`", "Supprimer un giveaway"),
            ("`giveaway list`", "Lister les giveaways"),
            ("`invites`", "Voir ses invitations"),
            ("`inviteleaderboard`", "Classement invitations"),
            ("`inviteadd`", "Ajouter des invitations"),
            ("`inviteremove`", "Retirer des invitations"),
            ("`invitereset`", "Réinitialiser"),
            ("`reward add`", "Récompense d'invitation"),
        ],
    },
    "📩 Modmail & Rôles": {
        "color": 0xE67E22,
        "commands": [
            ("`modmail setup`", "Configurer le modmail"),
            ("`modmail disable`", "Désactiver le modmail"),
            ("`modmail close`", "Fermer un ticket modmail"),
            ("`modmail blacklist`", "Blacklister un user"),
            ("`rolemenu create`", "Créer un menu de rôles"),
            ("`rolemenu add-role`", "Ajouter un rôle au menu"),
            ("`rolemenu mode`", "Changer le mode"),
            ("`support add`", "Ajouter un trigger soutien"),
            ("`support list`", "Lister les triggers"),
            ("`invitefilter add`", "Filtrer profils/invitations"),
        ],
    },
    "🎮 Jeux": {
        "color": 0x27AE60,
        "commands": [
            ("`tictactoe`", "Morpion"),
            ("`connect4`", "Puissance 4"),
            ("`rps`", "Pierre-Feuille-Ciseaux"),
            ("`hangman`", "Pendu"),
            ("`minesweeper`", "Démineur"),
            ("`memory`", "Jeu de mémoire"),
            ("`pairs`", "Paires contre un adversaire"),
            ("`pokemon`", "Devinez le Pokémon"),
            ("`rapido`", "Quiz rapide"),
        ],
    },
    "🖼️ Embeds": {
        "color": 0x34495E,
        "commands": [
            ("`embed create`", "Créer un embed interactif"),
            ("`embed edit`", "Modifier un embed existant"),
            ("`embed send`", "Envoyer dans un salon"),
            ("`embed dm`", "Envoyer en DM"),
            ("`embed import`", "Importer depuis un message"),
        ],
    },
}


class HelpSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=cat, emoji=cat.split()[0], value=cat)
            for cat in HELP_PAGES
        ]
        super().__init__(placeholder="Choisir une catégorie...", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        cat = self.values[0]
        data = HELP_PAGES[cat]
        e = discord.Embed(title=cat, color=data["color"])
        lines = [f"{name} — {desc}" for name, desc in data["commands"]]
        e.description = "\n".join(lines)
        e.set_footer(text="Préfixe: !  |  Slash: /  |  Toutes les commandes sont disponibles en slash et préfixe")
        await interaction.response.edit_message(embed=e)


class HelpView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)
        self.add_item(HelpSelect())


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="help", description="Afficher l'aide d'AkaBot")
    @app_commands.describe(category="Catégorie (optionnel)")
    async def help(self, ctx: commands.Context, *, category: str = None):
        if category:
            match = next((k for k in HELP_PAGES if category.lower() in k.lower()), None)
            if match:
                data = HELP_PAGES[match]
                e = discord.Embed(title=match, color=data["color"])
                lines = [f"{name} — {desc}" for name, desc in data["commands"]]
                e.description = "\n".join(lines)
                e.set_footer(text="Préfixe: !  |  Slash: /")
                return await ctx.send(embed=e)

        e = discord.Embed(
            title="🛡️ AkaBot — Aide",
            description=(
                "Bot de modération et protection complet.\n\n"
                "**Préfixe par défaut :** `!`\n"
                "**Slash commands :** `/`\n\n"
                "Sélectionne une catégorie dans le menu ci-dessous :"
            ),
            color=0x5865F2,
        )
        cats = list(HELP_PAGES.keys())
        col1 = "\n".join(cats[:6])
        col2 = "\n".join(cats[6:])
        e.add_field(name="Catégories", value=col1, inline=True)
        e.add_field(name="​", value=col2, inline=True)
        e.set_footer(text="AkaBot • Protection & Modération")
        if self.bot.user.avatar:
            e.set_thumbnail(url=self.bot.user.display_avatar.url)
        view = HelpView()
        await ctx.send(embed=e, view=view)


async def setup(bot):
    await bot.add_cog(Help(bot))

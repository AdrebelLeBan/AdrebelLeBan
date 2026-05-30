import re
import asyncio
import discord
from discord.ext import commands
from discord import app_commands
from typing import Optional
import logging

logger = logging.getLogger("akabot.channel_organizer")

_NUMBER_RE = re.compile(r'\d+')


def _sort_numbered_in_place(channels: list[discord.abc.GuildChannel]) -> list[discord.abc.GuildChannel]:
    """
    Sort channels that contain a number numerically, while keeping
    non-numbered channels at their exact original positions.

    Example: [logs-mod, Private 4, afk, Private 1, Private 2]
          -> [logs-mod, Private 1, afk, Private 2, Private 4]
    """
    numbered_indices = [i for i, ch in enumerate(channels) if _NUMBER_RE.search(ch.name)]
    if not numbered_indices:
        return list(channels)

    numbered_channels = [channels[i] for i in numbered_indices]
    sorted_numbered = sorted(
        numbered_channels,
        key=lambda ch: int(_NUMBER_RE.findall(ch.name)[-1]),
    )

    result = list(channels)
    for slot, ch in zip(numbered_indices, sorted_numbered):
        result[slot] = ch
    return result


class ChannelOrganizer(commands.Cog):
    """Trie les salons numérotés dans l'ordre numérique."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ------------------------------------------------------------------ #
    #  /organiser-salons                                                   #
    # ------------------------------------------------------------------ #
    @app_commands.command(
        name="organiser-salons",
        description="Trie les salons numérotés dans l'ordre numérique pour chaque catégorie",
    )
    @app_commands.describe(
        apercu="Afficher un aperçu sans modifier le serveur",
        categorie="Catégorie à trier (toutes les catégories si omis)",
    )
    @app_commands.default_permissions(manage_channels=True)
    async def organise_channels(
        self,
        interaction: discord.Interaction,
        apercu: bool = False,
        categorie: Optional[str] = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild

        # Resolve target categories
        if categorie:
            target = discord.utils.find(
                lambda c: c.name.lower() == categorie.lower(), guild.categories
            )
            if not target:
                await interaction.followup.send(
                    f"Catégorie **{categorie}** introuvable.", ephemeral=True
                )
                return
            cats = [target]
        else:
            cats = list(guild.categories)

        updates: list[tuple] = []
        report: list[str] = []
        total_moved = 0

        for cat in cats:
            channels = list(cat.channels)
            if not channels:
                continue

            sorted_ch = _sort_numbered_in_place(channels)
            moved = sum(1 for a, b in zip(sorted_ch, channels) if a.id != b.id)
            if moved == 0:
                continue

            total_moved += moved
            report.append(f"**{cat.name}** — {moved} salon(s) réordonné(s)")

            if not apercu:
                for i, ch in enumerate(sorted_ch):
                    updates.append((ch, {"position": i, "category": cat}))

        # Nothing to do
        if not report:
            await interaction.followup.send(
                embed=discord.Embed(
                    title="Tout est déjà en ordre !",
                    description="Les salons sont déjà correctement triés.",
                    color=discord.Color.green(),
                ),
                ephemeral=True,
            )
            return

        # Summary embed
        embed = discord.Embed(
            title="Aperçu — Réorganisation des salons" if apercu else "Réorganisation en cours…",
            description="\n".join(report),
            color=discord.Color.orange() if apercu else discord.Color.blue(),
        )
        embed.set_footer(text=f"Total : {total_moved} salon(s) concerné(s)")
        await interaction.followup.send(embed=embed, ephemeral=True)

        if apercu or not updates:
            return

        # Apply position updates in batches (Discord bulk endpoint)
        BATCH = 100
        try:
            for i in range(0, len(updates), BATCH):
                await guild.edit_channel_positions(*updates[i : i + BATCH])
                if i + BATCH < len(updates):
                    await asyncio.sleep(1)
        except discord.Forbidden:
            await interaction.followup.send(
                "Je n'ai pas la permission de gérer les salons (`Gérer les salons`).",
                ephemeral=True,
            )
            return
        except discord.HTTPException as exc:
            logger.error("edit_channel_positions failed: %s", exc)
            await interaction.followup.send(f"Erreur Discord : {exc}", ephemeral=True)
            return

        await interaction.followup.send(
            embed=discord.Embed(
                title="Réorganisation terminée !",
                description="\n".join(report),
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )

    # ------------------------------------------------------------------ #
    #  Autocomplete for `categorie`                                        #
    # ------------------------------------------------------------------ #
    @organise_channels.autocomplete("categorie")
    async def _cat_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        return [
            app_commands.Choice(name=c.name, value=c.name)
            for c in interaction.guild.categories
            if current.lower() in c.name.lower()
        ][:25]

    # ------------------------------------------------------------------ #
    #  /info-ordre  — show current order of a category                    #
    # ------------------------------------------------------------------ #
    @app_commands.command(
        name="info-ordre",
        description="Affiche l'ordre actuel et l'ordre trié d'une catégorie",
    )
    @app_commands.describe(categorie="Catégorie à analyser")
    @app_commands.default_permissions(manage_channels=True)
    async def info_ordre(
        self, interaction: discord.Interaction, categorie: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild

        cat = discord.utils.find(
            lambda c: c.name.lower() == categorie.lower(), guild.categories
        )
        if not cat:
            await interaction.followup.send(
                f"Catégorie **{categorie}** introuvable.", ephemeral=True
            )
            return

        channels = list(cat.channels)
        sorted_ch = _sort_numbered_in_place(channels)

        current_list = "\n".join(
            f"`{i+1}.` {ch.mention}" for i, ch in enumerate(channels)
        ) or "*vide*"
        sorted_list = "\n".join(
            f"`{i+1}.` {ch.mention}" for i, ch in enumerate(sorted_ch)
        ) or "*vide*"

        already_sorted = [c.id for c in sorted_ch] == [c.id for c in channels]
        color = discord.Color.green() if already_sorted else discord.Color.orange()

        embed = discord.Embed(title=f"Ordre — {cat.name}", color=color)
        # Truncate to Discord field limit
        embed.add_field(
            name="Ordre actuel",
            value=current_list[:1024],
            inline=True,
        )
        embed.add_field(
            name="Ordre trié",
            value=sorted_list[:1024],
            inline=True,
        )
        embed.set_footer(
            text="Déjà en ordre !" if already_sorted else "Utilisez /organiser-salons pour appliquer le tri."
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    @info_ordre.autocomplete("categorie")
    async def _info_cat_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        return [
            app_commands.Choice(name=c.name, value=c.name)
            for c in interaction.guild.categories
            if current.lower() in c.name.lower()
        ][:25]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChannelOrganizer(bot))

import discord
from discord.ext import commands
from discord import app_commands
import logging
import random
import asyncio
from typing import Optional

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.games")

# ── TicTacToe ────────────────────────────────────────────────────────────────

class TTTButton(discord.ui.Button):
    def __init__(self, x: int, y: int):
        super().__init__(style=discord.ButtonStyle.secondary, label="​", row=y, custom_id=f"ttt_{x}_{y}")
        self.x = x
        self.y = y

    async def callback(self, interaction: discord.Interaction):
        view: TTTView = self.view
        if interaction.user != view.current_player:
            return await interaction.response.send_message("It's not your turn!", ephemeral=True)
        if view.board[self.y][self.x] != 0:
            return await interaction.response.send_message("That spot is taken!", ephemeral=True)
        mark = 1 if view.current_player == view.player1 else 2
        view.board[self.y][self.x] = mark
        self.label = "❌" if mark == 1 else "⭕"
        self.style = discord.ButtonStyle.danger if mark == 1 else discord.ButtonStyle.primary
        self.disabled = True
        winner = view.check_winner()
        if winner:
            embed = EmbedBuilder.success(f"TicTacToe — {view.current_player.display_name} wins! 🎉")
            for item in view.children:
                item.disabled = True
            view.stop()
            return await interaction.response.edit_message(embed=embed, view=view)
        if all(view.board[r][c] != 0 for r in range(3) for c in range(3)):
            embed = EmbedBuilder.info("TicTacToe — It's a draw!")
            for item in view.children:
                item.disabled = True
            view.stop()
            return await interaction.response.edit_message(embed=embed, view=view)
        view.current_player = view.player2 if view.current_player == view.player1 else view.player1
        embed = discord.Embed(
            title="TicTacToe",
            description=f"Turn: {view.current_player.mention} ({'❌' if view.current_player == view.player1 else '⭕'})",
            color=discord.Color.blue(),
        )
        await interaction.response.edit_message(embed=embed, view=view)


class TTTView(discord.ui.View):
    def __init__(self, player1: discord.Member, player2: discord.Member):
        super().__init__(timeout=120)
        self.player1 = player1
        self.player2 = player2
        self.current_player = player1
        self.board = [[0]*3 for _ in range(3)]
        for y in range(3):
            for x in range(3):
                self.add_item(TTTButton(x, y))

    def check_winner(self) -> bool:
        b = self.board
        for i in range(3):
            if b[i][0] == b[i][1] == b[i][2] != 0:
                return True
            if b[0][i] == b[1][i] == b[2][i] != 0:
                return True
        if b[0][0] == b[1][1] == b[2][2] != 0:
            return True
        if b[0][2] == b[1][1] == b[2][0] != 0:
            return True
        return False


# ── Connect4 ─────────────────────────────────────────────────────────────────

class C4Button(discord.ui.Button):
    def __init__(self, col: int):
        super().__init__(style=discord.ButtonStyle.secondary, label=str(col + 1), row=0, custom_id=f"c4_{col}")
        self.col = col

    async def callback(self, interaction: discord.Interaction):
        view: C4View = self.view
        if interaction.user != view.current_player:
            return await interaction.response.send_message("It's not your turn!", ephemeral=True)
        col = self.col
        row = -1
        for r in range(5, -1, -1):
            if view.board[r][col] == 0:
                row = r
                break
        if row == -1:
            return await interaction.response.send_message("That column is full!", ephemeral=True)
        mark = 1 if view.current_player == view.player1 else 2
        view.board[row][col] = mark
        embed = view.render_embed()
        if view.check_winner(row, col, mark):
            embed.title = f"Connect 4 — {view.current_player.display_name} wins! 🎉"
            embed.color = discord.Color.green()
            for item in view.children:
                item.disabled = True
            view.stop()
        elif all(view.board[r][c] != 0 for r in range(6) for c in range(7)):
            embed.title = "Connect 4 — Draw!"
            view.stop()
        else:
            view.current_player = view.player2 if view.current_player == view.player1 else view.player1
        await interaction.response.edit_message(embed=embed, view=view)


class C4View(discord.ui.View):
    EMPTY, P1, P2 = "⬛", "🔴", "🔵"

    def __init__(self, player1: discord.Member, player2: discord.Member):
        super().__init__(timeout=120)
        self.player1 = player1
        self.player2 = player2
        self.current_player = player1
        self.board = [[0]*7 for _ in range(6)]
        for i in range(7):
            self.add_item(C4Button(i))

    def render_embed(self) -> discord.Embed:
        symbols = {0: self.EMPTY, 1: self.P1, 2: self.P2}
        rows = [" ".join(symbols[self.board[r][c]] for c in range(7)) for r in range(6)]
        board_str = "\n".join(rows)
        embed = discord.Embed(
            title="Connect 4",
            description=f"{board_str}\n\nTurn: {self.current_player.mention}",
            color=discord.Color.blue(),
        )
        return embed

    def check_winner(self, row: int, col: int, mark: int) -> bool:
        b = self.board
        directions = [(0,1),(1,0),(1,1),(1,-1)]
        for dr, dc in directions:
            count = 1
            for d in [1, -1]:
                r, c = row + dr*d, col + dc*d
                while 0 <= r < 6 and 0 <= c < 7 and b[r][c] == mark:
                    count += 1
                    r += dr*d
                    c += dc*d
            if count >= 4:
                return True
        return False


# ── RPS ──────────────────────────────────────────────────────────────────────

class RPSView(discord.ui.View):
    def __init__(self, player1: discord.Member, player2: discord.Member):
        super().__init__(timeout=60)
        self.player1 = player1
        self.player2 = player2
        self.choices: dict[int, str] = {}

    @discord.ui.button(label="🪨 Rock", style=discord.ButtonStyle.secondary, custom_id="rps_rock")
    async def rock(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "rock")

    @discord.ui.button(label="📄 Paper", style=discord.ButtonStyle.secondary, custom_id="rps_paper")
    async def paper(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "paper")

    @discord.ui.button(label="✂️ Scissors", style=discord.ButtonStyle.secondary, custom_id="rps_scissors")
    async def scissors(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "scissors")

    async def _choose(self, interaction: discord.Interaction, choice: str):
        if interaction.user not in [self.player1, self.player2]:
            return await interaction.response.send_message("You're not in this game!", ephemeral=True)
        self.choices[interaction.user.id] = choice
        await interaction.response.send_message(f"You chose **{choice}**!", ephemeral=True)
        if len(self.choices) == 2:
            await self._end(interaction)

    async def _end(self, interaction: discord.Interaction):
        c1 = self.choices.get(self.player1.id)
        c2 = self.choices.get(self.player2.id)
        beats = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
        if c1 == c2:
            result = "It's a draw!"
        elif beats[c1] == c2:
            result = f"{self.player1.mention} wins!"
        else:
            result = f"{self.player2.mention} wins!"
        embed = EmbedBuilder.info(
            "Rock-Paper-Scissors Result",
            f"{self.player1.mention}: **{c1}**\n{self.player2.mention}: **{c2}**\n\n{result}"
        )
        for item in self.children:
            item.disabled = True
        self.stop()
        try:
            await interaction.message.edit(embed=embed, view=self)
        except Exception:
            pass


# ── Minesweeper ───────────────────────────────────────────────────────────────

def build_minesweeper(size: int = 5, mines: int = 5) -> str:
    size = max(3, min(8, size))
    mines = min(mines, size * size - 1)
    board = [[0]*size for _ in range(size)]
    mine_positions = random.sample([(r,c) for r in range(size) for c in range(size)], mines)
    for r, c in mine_positions:
        board[r][c] = -1
    for r in range(size):
        for c in range(size):
            if board[r][c] == -1:
                continue
            count = sum(
                1 for dr in [-1,0,1] for dc in [-1,0,1]
                if (dr, dc) != (0, 0) and 0 <= r+dr < size and 0 <= c+dc < size and board[r+dr][c+dc] == -1
            )
            board[r][c] = count
    emojis = ["0️⃣","1️⃣","2️⃣","3️⃣","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣"]
    rows = []
    for r in range(size):
        row = []
        for c in range(size):
            if board[r][c] == -1:
                row.append("||💣||")
            else:
                row.append(f"||{emojis[board[r][c]]}||")
        rows.append("".join(row))
    return "\n".join(rows)


# ── Hangman ───────────────────────────────────────────────────────────────────

HANGMAN_WORDS = ["python", "discord", "javascript", "computer", "programming", "keyboard", "algorithm", "database", "network", "interface"]
HANGMAN_STAGES = [
    "```\n  +---+\n  |   |\n      |\n      |\n      |\n      |\n=========```",
    "```\n  +---+\n  |   |\n  O   |\n      |\n      |\n      |\n=========```",
    "```\n  +---+\n  |   |\n  O   |\n  |   |\n      |\n      |\n=========```",
    "```\n  +---+\n  |   |\n  O   |\n /|   |\n      |\n      |\n=========```",
    "```\n  +---+\n  |   |\n  O   |\n /|\\  |\n      |\n      |\n=========```",
    "```\n  +---+\n  |   |\n  O   |\n /|\\  |\n /    |\n      |\n=========```",
    "```\n  +---+\n  |   |\n  O   |\n /|\\  |\n / \\  |\n      |\n=========```",
]

class HangmanGame:
    def __init__(self, word: str, player: discord.Member):
        self.word = word.lower()
        self.player = player
        self.guessed: set[str] = set()
        self.wrong: int = 0

    @property
    def display(self) -> str:
        return " ".join(c if c in self.guessed else "_" for c in self.word)

    @property
    def won(self) -> bool:
        return all(c in self.guessed for c in self.word)

    @property
    def lost(self) -> bool:
        return self.wrong >= 6

    def guess(self, letter: str) -> str:
        letter = letter.lower()
        if letter in self.guessed:
            return "already_guessed"
        self.guessed.add(letter)
        if letter in self.word:
            return "correct"
        self.wrong += 1
        return "wrong"


# ── Games Cog ─────────────────────────────────────────────────────────────────

class Games(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._hangman_games: dict[int, HangmanGame] = {}

    @commands.hybrid_command(name="tictactoe", description="Jouer au TicTacToe")
    @app_commands.describe(opponent="Adversaire")
    async def tictactoe(self, ctx: commands.Context, opponent: discord.Member):
        if opponent == ctx.author:
            return await ctx.send(embed=EmbedBuilder.error("You can't play against yourself!"))
        if opponent.bot:
            return await ctx.send(embed=EmbedBuilder.error("You can't play against a bot!"))
        view = TTTView(ctx.author, opponent)
        embed = discord.Embed(
            title="TicTacToe",
            description=f"{ctx.author.mention} ❌ vs {opponent.mention} ⭕\n\nTurn: {ctx.author.mention} ❌",
            color=discord.Color.blue(),
        )
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="connect4", description="Jouer au Connect4")
    @app_commands.describe(opponent="Adversaire")
    async def connect4(self, ctx: commands.Context, opponent: discord.Member):
        if opponent == ctx.author:
            return await ctx.send(embed=EmbedBuilder.error("You can't play against yourself!"))
        if opponent.bot:
            return await ctx.send(embed=EmbedBuilder.error("You can't play against a bot!"))
        view = C4View(ctx.author, opponent)
        embed = view.render_embed()
        embed.description = f"{ctx.author.mention} 🔴 vs {opponent.mention} 🔵\n\n" + (embed.description or "")
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="rps", description="Pierre-Feuille-Ciseaux")
    @app_commands.describe(opponent="Adversaire")
    async def rps(self, ctx: commands.Context, opponent: discord.Member):
        if opponent == ctx.author:
            return await ctx.send(embed=EmbedBuilder.error("You can't play against yourself!"))
        view = RPSView(ctx.author, opponent)
        embed = discord.Embed(
            title="Rock-Paper-Scissors",
            description=f"{ctx.author.mention} vs {opponent.mention}\n\nBoth players choose secretly!",
            color=discord.Color.blue(),
        )
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="minesweeper", description="Démineur")
    @app_commands.describe(size="Taille de la grille (3-8)")
    async def minesweeper(self, ctx: commands.Context, size: int = 5):
        size = max(3, min(8, size))
        mines = max(1, (size * size) // 4)
        board = build_minesweeper(size, mines)
        embed = discord.Embed(
            title=f"Minesweeper ({size}x{size}, {mines} mines)",
            description=board,
            color=discord.Color.green(),
        )
        embed.set_footer(text="Click the spoilers to reveal! Avoid the bombs 💣")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="hangman", description="Pendu")
    @app_commands.describe(word="Mot à deviner (laissez vide pour aléatoire)")
    async def hangman(self, ctx: commands.Context, word: str = None):
        if ctx.author.id in self._hangman_games:
            return await ctx.send(embed=EmbedBuilder.error("You already have an active hangman game! Finish it first."))
        chosen = (word or random.choice(HANGMAN_WORDS)).lower()
        if not chosen.isalpha():
            return await ctx.send(embed=EmbedBuilder.error("Word must only contain letters."))
        game = HangmanGame(chosen, ctx.author)
        self._hangman_games[ctx.author.id] = game
        embed = discord.Embed(
            title="Hangman",
            description=(
                f"{HANGMAN_STAGES[0]}\n"
                f"Word: `{game.display}`\n"
                f"Letters: {len(chosen)}\n\n"
                "Reply with a letter to guess! Type `stop` to quit."
            ),
            color=discord.Color.blue(),
        )
        await ctx.send(embed=embed)
        def check(m):
            return m.author == ctx.author and m.channel == ctx.channel and len(m.content) >= 1
        while not game.won and not game.lost:
            try:
                msg = await self.bot.wait_for("message", check=check, timeout=60)
            except asyncio.TimeoutError:
                del self._hangman_games[ctx.author.id]
                return await ctx.send("Hangman timed out!")
            content = msg.content.strip()
            if content.lower() == "stop":
                del self._hangman_games[ctx.author.id]
                return await ctx.send(f"Game stopped. The word was **{chosen}**.")
            if len(content) == 1 and content.isalpha():
                result = game.guess(content)
                color = discord.Color.green() if result == "correct" else discord.Color.red() if result == "wrong" else discord.Color.orange()
                stage = HANGMAN_STAGES[min(game.wrong, 6)]
                wrong_letters = ", ".join(sorted(g for g in game.guessed if g not in game.word))
                embed = discord.Embed(
                    title="Hangman",
                    description=(
                        f"{stage}\n"
                        f"Word: `{game.display}`\n"
                        f"Wrong ({game.wrong}/6): {wrong_letters or 'none'}"
                    ),
                    color=color,
                )
                await ctx.send(embed=embed)
        del self._hangman_games[ctx.author.id]
        if game.won:
            await ctx.send(embed=EmbedBuilder.success(f"You won! The word was **{chosen}**! 🎉"))
        else:
            await ctx.send(embed=EmbedBuilder.error(f"Game over! The word was **{chosen}**."))

    @commands.hybrid_command(name="rapido", description="Quiz rapide!")
    async def rapido(self, ctx: commands.Context):
        questions = [
            ("What is 7 × 8?", "56"),
            ("What is the capital of France?", "paris"),
            ("What is 15 + 27?", "42"),
            ("How many sides does a hexagon have?", "6"),
            ("What is the square root of 144?", "12"),
            ("What year did World War 2 end?", "1945"),
            ("How many planets are in the solar system?", "8"),
            ("What is 100 ÷ 4?", "25"),
        ]
        question, answer = random.choice(questions)
        embed = discord.Embed(
            title="⚡ Rapido Quiz!",
            description=f"**{question}**\n\nFirst to answer wins! (30 seconds)",
            color=discord.Color.yellow(),
        )
        await ctx.send(embed=embed)
        def check(m):
            return m.channel == ctx.channel and not m.author.bot and m.content.strip().lower() == answer.lower()
        try:
            winner_msg = await self.bot.wait_for("message", check=check, timeout=30)
            await ctx.send(embed=EmbedBuilder.success(f"🎉 {winner_msg.author.mention} got it! The answer was **{answer}**!"))
        except asyncio.TimeoutError:
            await ctx.send(embed=EmbedBuilder.info("Time's up!", f"Nobody answered. The answer was **{answer}**."))

    @commands.hybrid_command(name="pokemon", description="Devinez le Pokémon!")
    async def pokemon(self, ctx: commands.Context):
        pokemon_list = [
            ("Pikachu", "⬛⬛⬛⬛⬛⬛\n⬛🟡🟡⬛⬛⬛\n⬛🟡🟡🟡⬛⬛\n⬛🟡🟡⬛⬛⬛\n🟡🟡🟡🟡🟡⬛\n⬛⬛🟡⬛⬛⬛"),
            ("Charmander", "⬛⬛🟠⬛⬛\n⬛🟠🟠🟠⬛\n🟠🟠🟠🟠🟠\n⬛🟠🟠⬛⬛\n⬛⬛🟠⬛⬛"),
            ("Bulbasaur", "⬛🟢🟢⬛\n🟢🟢🟢🟢\n🟢🟢🟢🟢\n⬛🟢🟢⬛"),
            ("Squirtle", "⬛🔵🔵⬛\n🔵🔵🔵🔵\n🔵⬛⬛🔵\n⬛🔵🔵⬛"),
            ("Mewtwo", "⬛⬛🟣⬛⬛\n⬛🟣🟣🟣⬛\n🟣🟣🟣🟣🟣\n⬛🟣⬛🟣⬛\n⬛🟣⬛🟣⬛"),
        ]
        name, silhouette = random.choice(pokemon_list)
        # Show silhouette only
        embed = discord.Embed(
            title="Who's that Pokémon?",
            description=f"```\n{silhouette}\n```\nType your answer! (30 seconds)",
            color=discord.Color.dark_purple(),
        )
        await ctx.send(embed=embed)
        def check(m):
            return m.channel == ctx.channel and not m.author.bot and m.content.strip().lower() == name.lower()
        try:
            winner = await self.bot.wait_for("message", check=check, timeout=30)
            await ctx.send(embed=EmbedBuilder.success(f"🎉 {winner.author.mention} got it! It was **{name}**!"))
        except asyncio.TimeoutError:
            await ctx.send(embed=EmbedBuilder.info("Time's up!", f"It was **{name}**!"))

    @commands.hybrid_command(name="memory", description="Jeu de mémoire")
    async def memory(self, ctx: commands.Context):
        emojis = ["🍎","🍊","🍋","🍇","🍓","🍑","🍒","🥝"]
        pairs = emojis * 2
        random.shuffle(pairs)
        # Display as hidden
        embed = discord.Embed(
            title="Memory Game",
            description="Match the pairs! Use `/memory guess` to play.\n" + " ".join("❓" for _ in pairs),
            color=discord.Color.blue(),
        )
        embed.set_footer(text="This is a simplified memory display game.")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="pairs", description="Jeu de paires contre un adversaire")
    @app_commands.describe(opponent="Adversaire")
    async def pairs(self, ctx: commands.Context, opponent: discord.Member):
        embed = discord.Embed(
            title="Pairs Game",
            description=f"{ctx.author.mention} vs {opponent.mention}\n\nPairs game coming soon — stay tuned!",
            color=discord.Color.blue(),
        )
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Games(bot))

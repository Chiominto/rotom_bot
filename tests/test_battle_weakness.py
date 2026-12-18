import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from utils.functions.weakness_embed import (
    build_user_weakness_embed_w_o_cache,
    get_pokemon_from_input,
)
from utils.listener_func.battle_weakness import weakness_chart


class WeaknessLookupTests(unittest.TestCase):
    def test_christmas_uses_base_pokemon_and_preserves_variant(self):
        for name, tag in (
            ("Venusaur (Christmas)", ""),
            ("Shiny Venusaur (Christmas)", "Shiny"),
            ("Golden Venusaur (Christmas)", "Golden"),
        ):
            with self.subTest(name=name):
                self.assertEqual(get_pokemon_from_input(name), ("venusaur", tag, 3))

        with patch("utils.cache.utilities_cache.get_weakness_data", return_value=None), \
             patch("utils.cache.utilities_cache.upsert_weakness_data_cache"):
            embed = build_user_weakness_embed_w_o_cache("Venusaur (Christmas)", "full")
        self.assertIsNotNone(embed)
        self.assertIn("Venusaur", embed.title)
        self.assertIn("**2x**", embed.description)

    def test_other_parenthesized_forms_are_not_treated_as_cosmetic(self):
        with patch("utils.functions.weakness_embed.pretty_log"):
            self.assertEqual(get_pokemon_from_input("Venusaur (Unknown)"), (None, None, None))
        self.assertEqual(get_pokemon_from_input("Unown (!)")[0], "unown")
        self.assertEqual(get_pokemon_from_input("Mega Venusaur (Christmas)")[0], "mega-venusaur")


class WeaknessListenerTests(unittest.IsolatedAsyncioTestCase):
    async def test_christmas_pokemon_sends_weakness_embed(self):
        embed = discord.Embed(
            title="pikapikapi vs. Opponent",
            description="**Opponent** sent out a Pokemon!",
        )
        embed.add_field(name="Enemy Team", value="**Venusaur (Christmas)** HP 100/100")
        channel = SimpleNamespace(name="test", send=AsyncMock())
        message = SimpleNamespace(id=123456788, embeds=[embed], channel=channel)

        with patch(
            "utils.cache.utilities_cache.fetch_user_utility_setting_cache_by_user_name",
            return_value="full",
        ), patch("utils.cache.utilities_cache.get_weakness_data", return_value=None), \
             patch("utils.cache.utilities_cache.upsert_weakness_data_cache"), \
             patch("utils.listener_func.battle_weakness.processed_weakness_messages", set()):
            await weakness_chart(None, message)

        channel.send.assert_awaited_once()
        sent_embed = channel.send.await_args.kwargs["embed"]
        self.assertIn("Venusaur", sent_embed.title)
        self.assertIn("**2x**", sent_embed.description)

    async def test_unresolved_pokemon_is_not_sent(self):
        embed = discord.Embed(
            title="pikapikapi vs. Opponent",
            description="**Opponent** sent out a Pokemon!",
        )
        embed.add_field(name="Enemy Team", value="**Unknown Pokemon** HP 100/100")
        channel = SimpleNamespace(name="test", send=AsyncMock())
        message = SimpleNamespace(id=123456789, embeds=[embed], channel=channel)

        with patch(
            "utils.cache.utilities_cache.fetch_user_utility_setting_cache_by_user_name",
            return_value="full",
        ), patch(
            "utils.listener_func.battle_weakness.build_user_weakness_embed_w_o_cache",
            return_value=None,
        ), patch("utils.listener_func.battle_weakness.pretty_log") as log, patch(
            "utils.listener_func.battle_weakness.processed_weakness_messages", set()
        ):
            await weakness_chart(None, message)

        channel.send.assert_not_awaited()
        log.assert_called_once()


if __name__ == "__main__":
    unittest.main()

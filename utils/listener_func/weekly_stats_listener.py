import re

import discord

from constants.celestial_constants import (CELESTIAL_TEXT_CHANNELS,
                                           DEFAULT_EMBED_COLOR,
                                           MONTHLY_REQUIREMENT,
                                           WEEKLY_REQUIREMENT)
from utils.cache.cache_list import (celestial_members_cache,
                                    processed_weekly_stats_messages,
                                    weekly_goal_cache)
from utils.db.monthly_goal_tracker import upsert_monthly_goal
from utils.db.weekly_goal_tracker import upsert_weekly_goal
from utils.functions.get_pokemeow_reply import (get_message_interaction_member,
                                                get_pokemeow_reply)
from utils.functions.stats_parsers import (parse_clan_stats_message,
                                           split_known_and_unknown_members)
from utils.logs.debug_log import debug_log, enable_debug
from utils.logs.pretty_log import pretty_log

from .pokemon_caught_listener import goal_checker
from utils.functions.time_checks import is_saturday_near_midnight_est
# enable_debug(f"{__name__}.weekly_stats_listener")


def extract_current_page_number(footer_text: str) -> int | None:
    """
    Extracts the current page number from a PokéMeow stats embed footer.
    Returns the page number as an int, or None if not found.
    Example footer: "Page 1/5 • Stat categories: ;clan stats daily/weekly/monthly/yearly"
    """
    match = re.search(r"Page (\d+)", footer_text)
    if match:
        return int(match.group(1))
    return None


async def weekly_stats_listener(
    bot: discord.Client, before_message: discord.Message, after_message: discord.Message
):
    # Check if its Saturday near midnight in US Eastern time
    if is_saturday_near_midnight_est():
        debug_log("It's Saturday near midnight EST. Exiting weekly_stats_listener.")
        return

    embed = after_message.embeds[0] if after_message.embeds else None
    if not embed:
        debug_log("No embed found in edited message. Exiting weekly_stats_listener.")
        return
    embed_footer = embed.footer.text
    embed_description = embed.description or ""
    debug_log(
        f"Weekly stats embed received: message_id={after_message.id}, footer={embed_footer!r}, description_len={len(embed_description)}"
    )

    # Get command user
    command_user: discord.Member = await get_pokemeow_reply(before_message)
    debug_log(
        f"Extracted command user from PokéMeow reply: {command_user.name if command_user else 'None'}"
    )
    if not command_user:
        # Fallback to interaction user
        debug_log("No command user from reply. Falling back to interaction member.")
        command_user = get_message_interaction_member(before_message)
        if not command_user:
            debug_log("No interaction member found. Exiting weekly_stats_listener.")
            return
    debug_log(f"Resolved command user: {command_user.name} ({command_user.id})")

    command_user_id = command_user.id
    command_user_name = command_user.name
    guild = after_message.guild

    # Extract current page number
    current_page = extract_current_page_number(embed_footer)
    debug_log(f"Extracted current_page={current_page} from footer.")
    # Check if current page and message id is in processed messages
    key = (after_message.id, current_page)
    if key in processed_weekly_stats_messages:
        debug_log(f"Message/page key already processed: {key}. Skipping.")
        return
    processed_weekly_stats_messages.add(key)
    debug_log(f"Queued message/page key as processed: {key}")

    # Check if command user is in monthly and weekly goal caches
    from utils.cache.cache_list import (celestial_members_cache,
                                        monthly_goal_cache)

    clan_member_info = celestial_members_cache.get(command_user_id)
    personal_channel_id = (
        clan_member_info.get("channel_id") if clan_member_info else None
    )
    debug_log(
        f"Cache check for command user {command_user_id}: in_weekly_cache={command_user_id in weekly_goal_cache}, in_monthly_cache={command_user_id in monthly_goal_cache}, personal_channel_id={personal_channel_id}"
    )
    if command_user_id not in weekly_goal_cache:
        debug_log(
            f"Command user {command_user_id} missing in weekly_goal_cache. Upserting defaults."
        )
        await upsert_weekly_goal(
            bot=bot,
            user_id=command_user_id,
            user_name=command_user_name,
            channel_id=personal_channel_id,
            pokemon_caught=0,
            fish_caught=0,
            battles_won=0,
            weekly_requirement_mark=False,
        )
    if command_user_id not in monthly_goal_cache:
        debug_log(
            f"Command user {command_user_id} missing in monthly_goal_cache. Upserting defaults."
        )
        await upsert_monthly_goal(
            bot=bot,
            user_id=command_user_id,
            user_name=command_user_name,
            channel_id=personal_channel_id,
            pokemon_caught=0,
            fish_caught=0,
            battles_won=0,
            monthly_requirement_mark=False,
        )

    clan_members_stats = parse_clan_stats_message(embed_description)
    from utils.cache.celestial_members_cache import (
        fetch_user_id_by_user_name_or_pokemeow_name_cache,
    )

    resolved_clan_members = []
    command_user_page_catches = None
    for username, catches, fishes in clan_members_stats:
        if username == "neverlikenever_42984":
            member_id = 1327864338018730044
        else:
            member_id = fetch_user_id_by_user_name_or_pokemeow_name_cache(username)
        resolved_clan_members.append((username, catches, fishes, member_id))
        if member_id == command_user_id:
            command_user_page_catches = catches

    top_line_catches = 0
    # PokéMeow has used both "with 1,234 catches" and "for Catches — 1234".
    user_top_line_match = re.search(
        r"You're Rank \d+ in your clan's weekly stats(?:\s+for\s+Catches)?\s*[—-]\s*(?:with\s+)?([\d,]+)(?:\s+catches)?[!.]?",
        embed_description,
        re.IGNORECASE,
    )
    top_line_catches = 0
    if user_top_line_match:
        top_line_catches = int(user_top_line_match.group(1).replace(",", ""))
        if (
            command_user_page_catches is not None
            and command_user_page_catches != top_line_catches
        ):
            pretty_log(
                "warning",
                f"Weekly stats top-line mismatch for {command_user_name}: "
                f"top line={top_line_catches}, ranked row={command_user_page_catches}; "
                "using the ranked row.",
                label="💠 WEEKLY STATS PARSE",
                bot=bot,
            )
            top_line_catches = command_user_page_catches
        debug_log(
            f"Parsed top line catches for {command_user_name}: {top_line_catches} (page={current_page})"
        )
        pretty_log(
            "info",
            f"Top line catches for {command_user_name}: {top_line_catches}",
            label="💠 WEEKLY STATS DEBUG",
            bot=bot,
        )
        # Goal checking
        if top_line_catches >= WEEKLY_REQUIREMENT and current_page == 1:
            await goal_checker(
                bot=bot,
                user_id=command_user_id,
                user_name=command_user_name,
                channel=after_message.channel,
                top_line_weekly_catches=top_line_catches,
                guild=guild,
                context="stats_command",
            )
            pretty_log(
                "info",
                f"Weekly stats listener: User {command_user_name} ({command_user_id}) has {top_line_catches} weekly catches.",
            )
    else:
        debug_log("Could not parse top line catches from embed description.")

    debug_log(f"Parsed clan member stats entries: {len(clan_members_stats)}")
    if not clan_members_stats:
        debug_log("No clan member stats parsed from embed description. Exiting.")
        return

    upserts_count = 0
    goal_checks_count = 0
    for username, catches, fishes, member_id in resolved_clan_members:
        if member_id is None:
            pretty_log(
                "info",
                f"[WEEKLY STATS] Skipping upsert: Could not resolve user_id for username '{username}'",
                label="💥 WEEKLY STATS USER_ID NULL",
                bot=bot,
            )
            continue

        member_info = celestial_members_cache.get(member_id)
        channel_id = member_info.get("channel_id") if member_info else None
        # Keep mark state so already-announced users don't get duplicate posts.
        existing_mark = weekly_goal_cache.get(member_id, {}).get(
            "weekly_requirement_mark", False
        )
        await upsert_weekly_goal(
            bot=bot,
            user_id=member_id,
            user_name=username,
            channel_id=channel_id,
            pokemon_caught=catches,
            fish_caught=fishes,
            battles_won=0,
            weekly_requirement_mark=existing_mark,
        )
        upserts_count += 1

        # Run goal checks for anyone meeting the weekly threshold on this page.
        total_catches = catches + fishes
        if (
            catches >= WEEKLY_REQUIREMENT
            or fishes >= WEEKLY_REQUIREMENT
            or total_catches >= WEEKLY_REQUIREMENT
        ):
            await goal_checker(
                bot=bot,
                user_id=member_id,
                user_name=username,
                channel=after_message.channel,
                top_line_weekly_catches=catches,
                context="stats_command",
                guild=guild,
            )
            goal_checks_count += 1

    debug_log(
        f"Weekly stats upserts complete: upserts={upserts_count}, goal_checks={goal_checks_count}, page={current_page}"
    )
    pretty_log(
        "info",
        f"Weekly stats listener processed message ID {after_message.id} for page {current_page}.",
        label="💠 WEEKLY STATS DEBUG",
        bot=bot,
    )
    debug_log(
        f"weekly_stats_listener finished: message_id={after_message.id}, page={current_page}, top_line_catches={top_line_catches}"
    )

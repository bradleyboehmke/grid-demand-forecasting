"""Approvals: candidates from scheduled retraining that wait for a person to make one champion."""

import os

import streamlit as st

import shared
from grid_forecast import promote

st.title("Approvals")
state = shared.state()
token = os.environ.get(promote.TOKEN_ENV)
st.caption("Scheduled retraining registers a candidate every Monday and applies the promotion gate "
           "(config/gate.yaml), but a candidate that passes waits here until a person approves it. Only a "
           "version that passed can be approved. Approving an earlier champion rolls back.")

shown = promote.overview(state)
if shown.champion is None:
    st.info(f"The registry in `{state}` has no champion yet. Train the first one, which becomes champion "
            "without approval:\n\n```bash\nuv run python -m grid_forecast.pipeline\n```\n\nThen reload this page.")
    st.stop()

if token:
    st.info("Approve dispatches the promote workflow (promote.yml) on GitHub, which approves on the `live` "
            f"branch in the name of the token's owner ({promote.TOKEN_ENV}). Pull `live` to see it here.")
else:
    st.warning(f"Approvals here are local: they change the registry in `{state}` only. On a clone of `live`, the approval reaches "
               f"`live` once someone commits and pushes it. Set {promote.TOKEN_ENV} to approve through "
               "the promote workflow on GitHub instead.")
if "approved" in st.session_state:
    st.success(st.session_state.pop("approved"))

st.subheader("Champion")
champion = shown.versions[shown.champion]
if shown.champion_approval:
    approval = shown.champion_approval
    st.markdown(f"Version {shown.champion}, approved by {approval['approver'] or 'no one named'} "
                f"at {approval['approved_at']}.")
elif champion.made_champion:
    st.markdown(f"Version {shown.champion}, made champion by the pipeline when it was registered, "
                f"{champion.registered_at:%Y-%m-%d %H:%M} UTC, without an approval.")
else:
    st.markdown(f"Version {shown.champion}. approvals.csv doesn't say who made it champion.")


def registered(version: promote.Version) -> str:
    return f"registered {version.registered_at:%Y-%m-%d %H:%M} UTC"


def scores(version: promote.Version):
    """Holdout MAPE by operator beside the champion's and the yardsticks, with the gate's checks."""
    st.markdown(f"Gate: **{'passed' if version.passed else 'failed'}**, {version.reason}. "
                f"Gated against {version.against}.")
    if version.scores.empty:
        st.write("The run logged no holdout scores.")
        return
    table = version.scores
    if not version.checks.empty:
        table = table.join(version.checks[["limit", "within limit"]])
    st.dataframe(table, column_config={c: st.column_config.NumberColumn(f"{c} (%)" if c != "limit" else c, format="%.2f")
                                       for c in ("candidate", "champion", "naive forecast", "operator forecast",
                                                 "limit")} | {"in_gate": "in gate"})


st.subheader("Awaiting approval")
if not shown.awaiting:
    st.write("No candidate is awaiting approval.")
for candidate in shown.awaiting:
    with st.expander(f"Version {candidate.version}, {registered(candidate)}",
                     expanded=candidate is shown.awaiting[0]):
        scores(candidate)

if shown.failed:
    with st.expander(f"Failed the gate ({len(shown.failed)}): these can't be approved"):
        for candidate in shown.failed:
            st.markdown(f"**Version {candidate.version}**, {registered(candidate)}")
            scores(candidate)

st.subheader("Approve")
choices = shown.approvable()
if not choices:
    st.write("Nothing to approve.")
else:
    version = st.selectbox("Version to make champion", choices, key="version", format_func=lambda v: (
        f"Version {v}, earlier champion" if v in shown.earlier_champions else f"Version {v}, awaiting approval"))
    caution = shown.caution(version)
    if caution:
        st.warning(caution)
    approver = "" if token else st.text_input("Your name, for approvals.csv", key="approver")
    if st.button(f"Approve version {version}", key="approve"):
        try:
            if token:
                url = promote.dispatch(state, version, token)
                done = (f"Asked GitHub to run the promote workflow for version {version}. It checks the "
                        "version again against `live`'s registry, and moves champion there if it can. "
                        + (f"Follow it at {url}" if url else "Follow it on the repository's Actions page."))
            else:
                entry = promote.approve(state, version, approver=approver.strip())
                done = f"Version {version} is now champion, replacing version {entry['replaced']}."
        except (ValueError, RuntimeError) as e:
            st.error(str(e))
        else:
            st.session_state["approved"] = done
            st.rerun()

st.subheader("Approval history")
if shown.history.empty:
    st.write("No approvals yet.")
else:
    st.dataframe(shown.history, hide_index=True)

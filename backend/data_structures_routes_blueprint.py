"""
Studify Backend – Data Structures API Routes Blueprint

Exposes REST endpoints under /api/ds for inspecting and interacting with
Studify's Array, Linked List, Stack, Queue, Tree, and Graph modules.
"""

from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.data_structures_module import (
    StudyArray,
    build_default_prereq_graph,
    build_default_topic_tree,
    get_user_ds,
)
from backend.database_connection_schema import get_db

ds_bp = Blueprint("ds", __name__, url_prefix="/api/ds")


@ds_bp.get("/overview")
@auth_required
def ds_overview():
    """Return a combined snapshot of all six data structures for the user."""
    queue, stack, linked_list = get_user_ds(g.user["id"])
    rows = (
        get_db()
        .execute(
            "SELECT id, name, units, status FROM courses WHERE user_id = ?",
            (g.user["id"],),
        )
        .fetchall()
    )
    courses_arr = StudyArray([dict(r) for r in rows])
    prereq_graph = build_default_prereq_graph()
    return jsonify(
        {
            "array": courses_arr.to_list(),
            "linkedList": linked_list.to_list(),
            "stack": stack.status(),
            "queue": queue.to_list(),
            "tree": build_default_topic_tree().to_dict(),
            "graph": prereq_graph.to_dict(),
            "studyOrder": prereq_graph.topological_order(),
        }
    )


@ds_bp.post("/queue")
@auth_required
def ds_queue_push():
    """Enqueue a focus session into the user's FIFO queue."""
    body = request.get_json(silent=True) or {}
    title = (body.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Session title is required."}), 400

    queue, _, linked_list = get_user_ds(g.user["id"])
    item = {"title": title, "when": (body.get("when") or "Scheduled").strip()}
    queue.enqueue(item)
    linked_list.append({"event": f"Queued session: {title}", "xp": 5})
    return jsonify({"queue": queue.to_list()}), 201


@ds_bp.post("/queue/next")
@auth_required
def ds_queue_pop():
    """Dequeue and start the next session in the FIFO queue."""
    queue, _, linked_list = get_user_ds(g.user["id"])
    nxt = queue.dequeue()
    if nxt is None:
        return jsonify({"error": "Focus queue is empty."}), 404

    linked_list.append({"event": f"Started session: {nxt['title']}", "xp": 15})
    return jsonify({"started": nxt, "queue": queue.to_list()})


@ds_bp.post("/stack/push")
@auth_required
def ds_stack_push():
    """Push a reversible action onto the user's undo stack."""
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    if not isinstance(action, dict):
        return jsonify({"error": "Action object is required."}), 400

    _, stack, _ = get_user_ds(g.user["id"])
    stack.push(action)
    return jsonify(stack.status()), 201


@ds_bp.post("/stack/undo")
@auth_required
def ds_stack_undo():
    """Pop the latest action from the undo stack onto the redo stack."""
    _, stack, _ = get_user_ds(g.user["id"])
    act = stack.undo()
    return jsonify({"undone": act, **stack.status()})


@ds_bp.post("/stack/redo")
@auth_required
def ds_stack_redo():
    """Pop the latest undone action from the redo stack back onto undo."""
    _, stack, _ = get_user_ds(g.user["id"])
    act = stack.redo()
    return jsonify({"redone": act, **stack.status()})


@ds_bp.get("/graph/path")
@auth_required
def ds_graph_path():
    """Compute the BFS prerequisite path and topological order between courses."""
    start = (request.args.get("from") or "").strip()
    goal = (request.args.get("to") or "").strip()
    prereq_graph = build_default_prereq_graph()
    return jsonify(
        {
            "from": start,
            "to": goal,
            "path": prereq_graph.bfs_path(start, goal),
            "order": prereq_graph.topological_order(),
        }
    )
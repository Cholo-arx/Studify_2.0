"""
Studify Backend – Custom Data Structures Module

Implements all six core data structures used by Studify:
- Array (StudyArray)
- Linked List (ActivityLinkedList)
- Stack (UndoRedoStack)
- Queue (FocusSessionQueue)
- Tree (TopicTreeNode)
- Graph (PrerequisiteGraph)
"""

from collections import deque


class StudyArray:
    """Dynamic Array wrapper for ordered course and leaderboard operations."""

    def __init__(self, items=None):
        self._items = list(items) if items is not None else []

    def append(self, value):
        self._items.append(value)

    def get(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def remove_at(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def sort_by(self, key_fn, reverse: bool = False):
        return sorted(self._items, key=key_fn, reverse=reverse)

    def to_list(self) -> list:
        return list(self._items)


class ListNode:
    """Node for a singly Linked List."""

    def __init__(self, value):
        self.value = value
        self.next = None


class ActivityLinkedList:
    """Singly Linked List storing sequential study activity events."""

    def __init__(self):
        self.head = None
        self.tail = None
        self.length = 0

    def append(self, value) -> None:
        node = ListNode(value)
        if not self.head:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self.length += 1

    def to_list(self) -> list:
        out = []
        cur = self.head
        while cur is not None:
            out.append(cur.value)
            cur = cur.next
        return out


class UndoRedoStack:
    """LIFO Stack pair powering task Undo/Redo history."""

    def __init__(self):
        self._undo = []
        self._redo = []

    def push(self, action: dict) -> None:
        self._undo.append(action)
        self._redo.clear()

    def undo(self):
        if not self._undo:
            return None
        action = self._undo.pop()
        self._redo.append(action)
        return action

    def redo(self):
        if not self._redo:
            return None
        action = self._redo.pop()
        self._undo.append(action)
        return action

    def status(self) -> dict:
        return {
            "undoCount": len(self._undo),
            "redoCount": len(self._redo),
            "undoStack": list(self._undo),
            "redoStack": list(self._redo),
        }


class FocusSessionQueue:
    """FIFO Queue managing upcoming 'Up next' study sessions."""

    def __init__(self, initial=None):
        self._queue = deque(initial or [])

    def enqueue(self, item: dict) -> None:
        self._queue.append(item)

    def dequeue(self):
        if not self._queue:
            return None
        return self._queue.popleft()

    def peek(self):
        return self._queue[0] if self._queue else None

    def to_list(self) -> list:
        return list(self._queue)


class TopicTreeNode:
    """Node for a hierarchical Course -> Topic -> Subtopic Tree."""

    def __init__(self, name: str, children=None):
        self.name = name
        self.children = list(children) if children else []

    def add_child(self, child_node) -> None:
        self.children.append(child_node)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "children": [c.to_dict() for c in self.children],
        }


class PrerequisiteGraph:
    """Directed Graph (Adjacency List) modeling course/topic prerequisites."""

    def __init__(self):
        self.adj = {}

    def add_node(self, node: str) -> None:
        if node not in self.adj:
            self.adj[node] = []

    def add_edge(self, src: str, dst: str) -> None:
        self.add_node(src)
        self.add_node(dst)
        if dst not in self.adj[src]:
            self.adj[src].append(dst)

    def bfs_path(self, start: str, goal: str) -> list:
        """Find shortest prerequisite path between two courses using BFS."""
        if start not in self.adj or goal not in self.adj:
            return []
        visited = {start}
        queue = deque([[start]])
        while queue:
            path = queue.popleft()
            node = path[-1]
            if node == goal:
                return path
            for nxt in self.adj.get(node, []):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(path + [nxt])
        return []

    def topological_order(self) -> list:
        """Return a valid course study sequence using Kahn's algorithm."""
        in_deg = {u: 0 for u in self.adj}
        for u in self.adj:
            for v in self.adj[u]:
                in_deg[v] = in_deg.get(v, 0) + 1
        queue = deque([u for u, d in in_deg.items() if d == 0])
        order = []
        while queue:
            u = queue.popleft()
            order.append(u)
            for v in self.adj.get(u, []):
                in_deg[v] -= 1
                if in_deg[v] == 0:
                    queue.append(v)
        return order

    def to_dict(self) -> dict:
        return {k: list(v) for k, v in self.adj.items()}


# Per-user in-memory data structure registries
user_focus_queues = {}
user_undo_stacks = {}
user_activity_lists = {}


def get_user_ds(user_id: int):
    """Retrieve or lazily initialize a user's queue, stack, and linked list."""
    if user_id not in user_focus_queues:
        user_focus_queues[user_id] = FocusSessionQueue([])
    if user_id not in user_undo_stacks:
        user_undo_stacks[user_id] = UndoRedoStack()
    if user_id not in user_activity_lists:
        user_activity_lists[user_id] = ActivityLinkedList()
    return (
        user_focus_queues[user_id],
        user_undo_stacks[user_id],
        user_activity_lists[user_id],
    )


def build_default_topic_tree() -> TopicTreeNode:
    """Build the default BSCpE 2-2 hierarchical topic tree."""
    root = TopicTreeNode("BSCpE 2-2 Curriculum")
    de = TopicTreeNode(
        "Differential Equation",
        [
            TopicTreeNode("1st Order ODE"),
            TopicTreeNode("Homogeneous"),
            TopicTreeNode("Exact ODE"),
        ],
    )
    dsa = TopicTreeNode(
        "Discrete Structure and Algorithm",
        [
            TopicTreeNode("Arrays & Linked Lists"),
            TopicTreeNode("Stacks & Queues"),
            TopicTreeNode("Trees & Graphs"),
        ],
    )
    root.add_child(de)
    root.add_child(dsa)
    return root


def build_default_prereq_graph() -> PrerequisiteGraph:
    """Build the default directed prerequisite graph between courses."""
    graph = PrerequisiteGraph()
    graph.add_edge("Computer Programming", "Discrete Structure and Algorithm")
    graph.add_edge("Discrete Mathematics", "Discrete Structure and Algorithm")
    graph.add_edge("Physics for Engineers", "Fundamentals in Electrical Circuits")
    graph.add_edge("Differential Equation", "Fundamentals in Electrical Circuits")
    return graph
# base.py
# The "contract" for every repository in this project.
# A repository is the ONLY part of the code that talks to the database.
# Every repository (users, restaurants, orders...) must have these 5 jobs.

# ABC = "Abstract Base Class": a class you can't use directly,
# only copy from (inherit). abstractmethod marks a job that MUST be filled in.
from abc import ABC, abstractmethod


class BaseRepository(ABC):
    """The jobs every repository must be able to do."""

    # Find one row by its id, e.g. user 5. Returns the row or None.
    @abstractmethod
    def get_by_id(self, item_id: int):
        pass  # "pass" = empty here; the real code goes in the child class

    # Return all rows, e.g. every restaurant.
    @abstractmethod
    def list(self):
        pass

    # Save a NEW row to the database and return it (with its new id).
    @abstractmethod
    def add(self, item):
        pass

    # Save changes to a row that already exists.
    @abstractmethod
    def update(self, item):
        pass

    # Remove a row from the database.
    @abstractmethod
    def delete(self, item):
        pass

# If a child class forgets one of these 5 jobs, Python refuses to
# create it and gives an error. That keeps every repository consistent,
# and lets the test use a fake repository with the same 5 jobs.
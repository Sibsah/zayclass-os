"""The attendance domain: daily student attendance and register closure.

This package owns only daily/school attendance for Students. Lesson, period, staff and transport
attendance are deliberate later concerns. An ``AttendanceRecord`` names the ``Enrollment`` in force at
mark time, so a later promotion does not rewrite which class, arm or session the attendance belonged to.
"""

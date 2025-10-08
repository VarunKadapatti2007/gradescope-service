"""
Gradescope Microservice
A Flask-based microservice that provides REST API endpoints for Gradescope integration
Uses the unofficial gradescopeapi Python library
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
from gradescopeapi.classes.connection import GSConnection
from datetime import datetime
import traceback
import sys
import os
from functools import wraps

app = Flask(__name__)
CORS(app)  # Enable CORS for Firebase Cloud Functions to call this service

# Cache for connections (optional - implement session management as needed)
connection_cache = {}


def handle_errors(f):
    """Decorator to handle errors consistently across endpoints"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except Exception as e:
            print(f"Error in {f.__name__}: {e}")
            print(traceback.format_exc())
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500
    return decorated_function


def get_connection(email, password):
    """
    Get or create a Gradescope connection
    Uses caching to avoid repeated logins (optional)
    """
    cache_key = email

    # Check if we have a cached connection
    if cache_key in connection_cache:
        return connection_cache[cache_key]

    # Create new connection
    connection = GSConnection()
    connection.login(email, password)

    # Cache for future use
    connection_cache[cache_key] = connection

    return connection


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({'status': 'healthy', 'service': 'gradescope-api'})


@app.route('/api/courses', methods=['POST'])
@handle_errors
def get_courses():
    """
    Get all courses for a user

    Request body:
    {
        "email": "student@ucdavis.edu",
        "password": "password123"
    }

    Response:
    {
        "courses": [
            {
                "id": "123456",
                "name": "ECS 36A",
                "full_name": "Programming & Problem Solving",
                "semester": "Fall",
                "year": "2024",
                "num_assignments": 10,
                "num_grades_published": 5
            },
            ...
        ]
    }
    """
    data = request.json
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({'error': 'Missing email or password'}), 400

    connection = get_connection(email, password)
    courses_data = connection.account.get_courses()

    # Convert to serializable format
    courses = []
    for course_id, course in courses_data.get('student', {}).items():
        courses.append({
            'id': course_id,
            'name': course.name,
            'full_name': course.full_name,
            'semester': course.semester,
            'year': course.year,
            'num_assignments': course.num_assignments,
            'num_grades_published': course.num_grades_published
        })

    return jsonify({'courses': courses})


@app.route('/api/assignments', methods=['POST'])
@handle_errors
def get_all_assignments():
    """
    Get all assignments across all courses for a user

    Request body:
    {
        "email": "student@ucdavis.edu",
        "password": "password123"
    }

    Response:
    {
        "assignments": [
            {
                "course_id": "123456",
                "course_name": "ECS 36A",
                "assignment_id": "789",
                "assignment_name": "Homework 1",
                "due_date": "2024-10-15T23:59:00",
                "release_date": "2024-10-08T00:00:00",
                "total_points": 100,
                "submission_status": "submitted",
                "url": "https://www.gradescope.com/courses/123456/assignments/789"
            },
            ...
        ]
    }
    """
    data = request.json
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({'error': 'Missing email or password'}), 400

    connection = get_connection(email, password)
    courses_data = connection.account.get_courses()

    all_assignments = []

    # Iterate through all student courses
    for course_id, course in courses_data.get('student', {}).items():
        try:
            assignments = connection.account.get_assignments(course_id)

            for assignment in assignments:
                assignment_data = {
                    'course_id': course_id,
                    'course_name': course.name,
                    'course_full_name': course.full_name,
                    'assignment_id': assignment.id,
                    'assignment_name': assignment.name,
                    'due_date': assignment.due_date.isoformat() if assignment.due_date else None,
                    'release_date': assignment.release_date.isoformat() if assignment.release_date else None,
                    'total_points': assignment.total_points if hasattr(assignment, 'total_points') else None,
                    'submission_status': assignment.submission_status if hasattr(assignment, 'submission_status') else 'unknown',
                    'url': f"https://www.gradescope.com/courses/{course_id}/assignments/{assignment.id}"
                }

                all_assignments.append(assignment_data)
        except Exception as e:
            print(f"Error fetching assignments for course {course_id}: {e}")
            # Continue with other courses even if one fails
            continue

    return jsonify({
        'assignments': all_assignments,
        'count': len(all_assignments)
    })


@app.route('/api/assignments/<course_id>', methods=['POST'])
@handle_errors
def get_course_assignments(course_id):
    """
    Get assignments for a specific course

    Request body:
    {
        "email": "student@ucdavis.edu",
        "password": "password123"
    }
    """
    data = request.json
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({'error': 'Missing email or password'}), 400

    connection = get_connection(email, password)
    assignments = connection.account.get_assignments(course_id)

    assignments_list = []
    for assignment in assignments:
        assignments_list.append({
            'assignment_id': assignment.id,
            'assignment_name': assignment.name,
            'due_date': assignment.due_date.isoformat() if assignment.due_date else None,
            'release_date': assignment.release_date.isoformat() if assignment.release_date else None,
            'total_points': assignment.total_points if hasattr(assignment, 'total_points') else None,
            'submission_status': assignment.submission_status if hasattr(assignment, 'submission_status') else 'unknown',
        })

    return jsonify({'assignments': assignments_list})


@app.route('/api/submission/<course_id>/<assignment_id>', methods=['POST'])
@handle_errors
def get_submission(course_id, assignment_id):
    """
    Get submission details for a specific assignment

    Request body:
    {
        "email": "student@ucdavis.edu",
        "password": "password123",
        "student_email": "student@ucdavis.edu"  # optional, defaults to logged-in user
    }
    """
    data = request.json
    email = data.get('email')
    password = data.get('password')
    student_email = data.get('student_email', email)

    if not email or not password:
        return jsonify({'error': 'Missing email or password'}), 400

    connection = get_connection(email, password)

    submission = connection.account.get_assignment_submission(
        student_email=student_email,
        course_id=course_id,
        assignment_id=assignment_id
    )

    return jsonify({'submission': submission})


@app.route('/api/logout', methods=['POST'])
@handle_errors
def logout():
    """
    Clear cached connection for a user

    Request body:
    {
        "email": "student@ucdavis.edu"
    }
    """
    data = request.json
    email = data.get('email')

    if email and email in connection_cache:
        del connection_cache[email]
        return jsonify({'message': 'Logged out successfully'})

    return jsonify({'message': 'No active session found'})


if __name__ == '__main__':
    # For local development
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)

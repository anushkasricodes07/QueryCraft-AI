-- For local MySQL, create and select querycraft_db.
-- For managed cloud MySQL (Aiven, TiDB Cloud, Railway, etc.), skip lines 4-5
-- if your database already exists or your user lacks CREATE DATABASE privileges.
CREATE DATABASE IF NOT EXISTS querycraft_db;
USE querycraft_db;

CREATE TABLE IF NOT EXISTS departments (
    department_id INT PRIMARY KEY,
    department_name VARCHAR(100) NOT NULL,
    location VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS employees (
    employee_id INT PRIMARY KEY,
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    job_title VARCHAR(100) NOT NULL,
    salary DECIMAL(10, 2) NOT NULL,
    hire_date DATE NOT NULL,
    department_id INT NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments(department_id)
);

INSERT IGNORE INTO departments (department_id, department_name, location) VALUES
(1, 'Engineering', 'Bengaluru'),
(2, 'Human Resources', 'Mumbai'),
(3, 'Marketing', 'Delhi'),
(4, 'Finance', 'Pune'),
(5, 'Data Science', 'Hyderabad');

INSERT IGNORE INTO employees
    (employee_id, first_name, last_name, email, job_title, salary, hire_date, department_id)
VALUES
(101, 'Aarav', 'Sharma', 'aarav.sharma@example.com', 'Software Engineer', 850000.00, '2022-06-15', 1),
(102, 'Priya', 'Nair', 'priya.nair@example.com', 'HR Specialist', 620000.00, '2021-11-08', 2),
(103, 'Rohan', 'Mehta', 'rohan.mehta@example.com', 'Marketing Analyst', 680000.00, '2023-02-20', 3),
(104, 'Ananya', 'Iyer', 'ananya.iyer@example.com', 'Financial Analyst', 740000.00, '2020-09-14', 4),
(105, 'Kabir', 'Verma', 'kabir.verma@example.com', 'Data Scientist', 1100000.00, '2022-01-10', 5),
(106, 'Meera', 'Reddy', 'meera.reddy@example.com', 'Backend Engineer', 920000.00, '2024-03-04', 1);

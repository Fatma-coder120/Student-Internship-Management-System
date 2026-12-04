USE sims;
CREATE TABLE IF NOT EXISTS supervisors (
 id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(100) NOT NULL,
 email VARCHAR(160) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL
);
CREATE TABLE IF NOT EXISTS student_profiles (
 student_id INT PRIMARY KEY, programme VARCHAR(120) NOT NULL DEFAULT '',
 phone VARCHAR(40) NOT NULL DEFAULT '', skills TEXT NOT NULL,
 FOREIGN KEY (student_id) REFERENCES students(id)
);
CREATE TABLE IF NOT EXISTS placements (
 id INT AUTO_INCREMENT PRIMARY KEY, application_id INT NOT NULL UNIQUE,
 coordinator_id INT NOT NULL, supervisor_id INT NULL,
 approved_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY (application_id) REFERENCES applications(id),
 FOREIGN KEY (coordinator_id) REFERENCES coordinators(id),
 FOREIGN KEY (supervisor_id) REFERENCES supervisors(id)
);
CREATE TABLE IF NOT EXISTS progress_reports (
 id INT AUTO_INCREMENT PRIMARY KEY, placement_id INT NOT NULL,
 report_text TEXT NOT NULL, submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY (placement_id) REFERENCES placements(id)
);
CREATE TABLE IF NOT EXISTS evaluations (
 id INT AUTO_INCREMENT PRIMARY KEY, placement_id INT NOT NULL UNIQUE,
 supervisor_id INT NOT NULL, rating INT NOT NULL, feedback TEXT NOT NULL,
 evaluated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY (placement_id) REFERENCES placements(id),
 FOREIGN KEY (supervisor_id) REFERENCES supervisors(id)
);

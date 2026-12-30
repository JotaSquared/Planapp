-- Solo sobre la semilla ficticia de una instalación de pruebas independiente.
-- Completa huecos de 7A salvo un examen y agrega un salón para paginación.
DO $$
DECLARE
  school uuid;
  academic uuid;
  term uuid;
  classroom_id uuid;
  assignment_id uuid;
  student_id uuid;
  book_id uuid;
BEGIN
  SELECT i.id,y.id,p.id INTO STRICT school,academic,term
  FROM institution i JOIN school_year y ON y.org=i.id JOIN period p ON p.yr=y.id
  WHERE i.code='CEDROS' AND y.year=2026 AND p.number=2;
  INSERT INTO score(book,room,activity,enrollment,value)
    SELECT b.id,b.room,a.id,e.id,CASE WHEN a.name='Taller' THEN 0 ELSE 1.11 END
    FROM classroom r JOIN book b ON b.room=r.id JOIN assignment x ON x.id=b.assignment
    JOIN subject s ON s.id=x.subject JOIN activity a ON a.book=b.id
    JOIN enrollment e ON e.room=r.id AND e.active JOIN student st ON st.id=e.student
    WHERE r.yr=academic AND r.label='7A' AND b.period=term AND NOT a.draft
      AND NOT (s.name='Ciencias' AND st.last_name='Suárez Ortiz' AND a.name='Examen')
    ON CONFLICT DO NOTHING;
  IF EXISTS(SELECT 1 FROM classroom WHERE yr=academic AND label='Prueba PDF') THEN RETURN; END IF;
  INSERT INTO classroom(yr,label) VALUES(academic,'Prueba PDF') RETURNING id INTO classroom_id;
  FOR j IN 1..3 LOOP
    INSERT INTO student(org,first_name,last_name)
      VALUES(school,CASE WHEN j=3 THEN '' ELSE 'Ángela María' END,
             CASE WHEN j=3 THEN 'Registro incompleto' ELSE 'Muñoz Vélez' END)
      RETURNING id INTO student_id;
    INSERT INTO enrollment(org,yr,room,student) VALUES(school,academic,classroom_id,student_id);
  END LOOP;
  INSERT INTO assignment(org,yr,room,subject,teacher)
    SELECT school,academic,classroom_id,s.id,a.id FROM subject s JOIN account a ON a.org=s.org
    WHERE s.org=school AND s.name='Álgebra' AND a.login='docente' RETURNING id INTO assignment_id;
  INSERT INTO book(yr,room,assignment,period) VALUES(academic,classroom_id,assignment_id,term)
    RETURNING id INTO book_id;
  INSERT INTO activity(book,name,goal,weight,draft)
    SELECT book_id,'Actividad '||j,
      'Logro '||j||'. Analiza <x> & compara cantidades.'||chr(10)||
      repeat('Explica cómo resolvió el problema, revisa los cálculos y comunica su razonamiento. ',8)||
      'Cierre '||j||'.',5,false
    FROM generate_series(1,20) AS j;
  UPDATE activity SET weight=4.00 WHERE book=book_id AND name='Actividad 20';
  INSERT INTO activity(book,name,goal,weight,draft) VALUES(book_id,'Síntesis <A> & B','',1,false);
  INSERT INTO score(book,room,activity,enrollment,value)
    SELECT book_id,classroom_id,a.id,e.id,1 FROM activity a CROSS JOIN enrollment e
    WHERE a.book=book_id AND e.room=classroom_id;
END $$;

      * One routine writes every label, and its callers say what kind.
      * No run says the kind it waits for but one whose shelf answers
      * '23', and the shelf's answer comes from a paragraph that is not
      * the program's own (ASK-SHELF): what waits for the label waits at
      * the caller's test of the answer, not inside that paragraph.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. PARCELS.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO 'CARDS'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CARD-FILE.
       01  CARD-LINE           PIC X(20).
       WORKING-STORAGE SECTION.
       01  CARD-ST             PIC XX.
       01  SHELF-STATE         PIC XX VALUE '00'.
       01  KIND-NOW            PIC X VALUE SPACE.
       01  PLAIN-LABEL         PIC X VALUE '1'.
       01  RED-LABEL           PIC X VALUE '2'.
       01  WEIGHT              PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARD-FILE
           MOVE PLAIN-LABEL TO KIND-NOW
           PERFORM WRITE-LABEL
           PERFORM ASK-SHELF
           IF SHELF-STATE = '23'
              MOVE RED-LABEL TO KIND-NOW
              PERFORM WRITE-LABEL
           END-IF
           CLOSE CARD-FILE
           STOP RUN.
       WRITE-LABEL.
           IF KIND-NOW = PLAIN-LABEL
              DISPLAY 'PLAIN'
           ELSE
              IF WEIGHT > 100
                 DISPLAY 'HEAVY'
              END-IF
              IF WEIGHT = 77
                 DISPLAY 'JUST SO'
              END-IF
           END-IF.
       ASK-SHELF.
           READ CARD-FILE
              AT END
                 MOVE '10' TO CARD-ST
           END-READ
           IF CARD-LINE(1:5) = 'EMPTY' AND CARD-ST = '00'
              MOVE '23' TO SHELF-STATE
              MOVE CARD-LINE(6:3) TO WEIGHT
           END-IF.

       IDENTIFICATION DIVISION.
       PROGRAM-ID. PORTER.
      * A porter's round.  Whatever happens is noted by one routine,
      * which is told by its caller what kind of note to make: the
      * callers that every round comes to all ask for a short note,
      * and only the one behind the locked gate asks for a long one.
      * No input changes what a caller asks for: the long note is had
      * by going to the other caller.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  ROUND-CARD.
           05 GATE-KEY         PIC 9(4).
           05 LAMPS            PIC 9(2).
           05 WEATHER          PIC X.
       01  KIND-OF-NOTE        PIC X VALUE SPACE.
       01  SHORT-NOTE          PIC X VALUE 'S'.
       01  LONG-NOTE           PIC X VALUE 'L'.
       PROCEDURE DIVISION.
       MAIN-LINE.
           ACCEPT ROUND-CARD.
           PERFORM SET-OUT.
           IF GATE-KEY = 4711
              PERFORM THROUGH-THE-GATE.
           PERFORM COME-HOME.
           STOP RUN.
       SET-OUT.
           MOVE SHORT-NOTE TO KIND-OF-NOTE.
           PERFORM MAKE-NOTE THRU MAKE-NOTE-EXIT.
       COME-HOME.
           MOVE SHORT-NOTE TO KIND-OF-NOTE.
           PERFORM MAKE-NOTE THRU MAKE-NOTE-EXIT.
       THROUGH-THE-GATE.
           MOVE LONG-NOTE TO KIND-OF-NOTE.
           PERFORM MAKE-NOTE THRU MAKE-NOTE-EXIT.
       MAKE-NOTE.
           IF KIND-OF-NOTE = SHORT-NOTE
              DISPLAY 'ALL WELL'
              GO TO MAKE-NOTE-EXIT.
           IF LAMPS > 20
              DISPLAY 'LAMPS LIT'.
           IF LAMPS < 5
              DISPLAY 'LAMPS OUT'.
           IF WEATHER = 'R'
              DISPLAY 'RAIN'.
           IF WEATHER = 'S'
              DISPLAY 'SNOW'.
       MAKE-NOTE-EXIT.
           EXIT.

       IDENTIFICATION DIVISION.
       PROGRAM-ID. FORKS.
      *> GO TO ... DEPENDING ON goes on with the next statement when the
      *> number is none of its places.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-N PIC 9.
       01 W-C PIC X.
       PROCEDURE DIVISION.
       MAIN-P.
           ACCEPT W-N.
           GO TO A-P B-P DEPENDING ON W-N.
           ACCEPT W-C.
           IF W-C = 'Q'
              DISPLAY 'Q'
           END-IF.
           GO TO E-P.
       A-P.
           DISPLAY 'A'.
           GO TO E-P.
       B-P.
           DISPLAY 'B'.
       E-P.
           STOP RUN.

       IDENTIFICATION DIVISION.
       PROGRAM-ID. ODDBOX.
      *  A shop packs parcels.  The packing is told the size of the box
      *  and knows two, and every caller asks for one of them, so what
      *  it does for any other never happens.  That is the shortest way
      *  to the checks below on paper; those that can be gone are longer.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO CARDS
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD CARD-FILE.
       01 CARD-RECORD.
          05 CARD-KIND               PIC X(2).
          05 CARD-CODE               PIC X(4).
          05 CARD-TOWN               PIC X(8).
          05 CARD-GRAMS             PIC 9(5).
       WORKING-STORAGE SECTION.
       01 CARD-ST                    PIC XX.
       01 BOX-SIZE                  PIC X VALUE 'S'.
       01 MARK-1                     PIC X VALUE 'N'.
       01 FAULTS                     PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           OPEN INPUT CARD-FILE.
           READ CARD-FILE AT END MOVE SPACES TO CARD-RECORD END-READ.
           MOVE 'S' TO BOX-SIZE.
           PERFORM PACK-BOX THRU PACK-BOX-EXIT.
           IF CARD-KIND = 'LG'
              MOVE 'L' TO BOX-SIZE
              PERFORM PACK-BOX THRU PACK-BOX-EXIT
           END-IF.
           IF CARD-KIND = 'CH'
              MOVE 'Y' TO MARK-1
           END-IF.
           READ CARD-FILE AT END MOVE SPACES TO CARD-RECORD END-READ.
           IF MARK-1 = 'Y'
              IF CARD-CODE = 'Q7X1'
                 PERFORM CHECKS
              END-IF
           END-IF.
           CLOSE CARD-FILE.
           STOP RUN.
       PACK-BOX.
           IF BOX-SIZE = 'L'
              DISPLAY 'LARGE'
              GO TO PACK-BOX-EXIT
           END-IF.
           IF BOX-SIZE = 'S'
              DISPLAY 'SMALL'
              GO TO PACK-BOX-EXIT
           END-IF.
           DISPLAY 'ODD SIZE'.
           PERFORM CHECKS.
       PACK-BOX-EXIT.
           EXIT.
       CHECKS.
           IF CARD-TOWN = SPACES
              ADD 1 TO FAULTS
           END-IF.
           IF CARD-TOWN = 'NOWHERE'
              ADD 1 TO FAULTS
           END-IF.
           IF CARD-GRAMS > 5000
              ADD 1 TO FAULTS
           END-IF.
           IF CARD-GRAMS = 77
              ADD 1 TO FAULTS
           END-IF.
           IF FAULTS > 2
              DISPLAY 'TOO MANY'
           END-IF.

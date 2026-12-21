       IDENTIFICATION DIVISION.
       PROGRAM-ID. TWOFILES.
      * Shelves and the books put back on them, both in the order of
      * the shelf number.  A book goes on the shelf with its number;
      * a shelf may get several books, or none.  What was counted is
      * looked at when both files are at their end.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SHELF-FILE ASSIGN TO 'SHELVES'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS SHELF-ST.
           SELECT BOOK-FILE ASSIGN TO 'BOOKS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS BOOK-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  SHELF-FILE.
       01  SHELF-REC.
           05 SHELF-NO         PIC 9(4).
           05 SHELF-ROOM       PIC 9(3).
           05 SHELF-KIND       PIC X.
       FD  BOOK-FILE.
       01  BOOK-REC.
           05 BOOK-SHELF       PIC 9(4).
           05 BOOK-SIZE        PIC X.
           05 BOOK-WIDTH       PIC 9(3).
       WORKING-STORAGE SECTION.
       01  SHELF-ST            PIC XX.
       01  BOOK-ST             PIC XX.
       01  S-NO                PIC 9(4) VALUE 0.
       01  S-ROOM              PIC 9(4) VALUE 0.
       01  S-KIND              PIC X VALUE SPACE.
       01  B-NO                PIC 9(4) VALUE 0.
       01  B-SIZE              PIC X VALUE SPACE.
       01  B-WIDTH             PIC 9(3) VALUE 0.
       01  LAST-SHELF          PIC 9(4) VALUE 0.
       01  ON-THIS-SHELF       PIC 9(3) VALUE 0.
       01  SHELVES-USED        PIC 9(3) VALUE 0.
       01  SHELVES-EMPTY       PIC 9(3) VALUE 0.
       01  BOOKS-LEFT-OVER     PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT SHELF-FILE BOOK-FILE
           PERFORM NEXT-SHELF
           PERFORM NEXT-BOOK
           PERFORM UNTIL S-NO = 9999 AND B-NO = 9999
              EVALUATE TRUE
                 WHEN S-NO = B-NO
                    PERFORM PUT-BACK
                    PERFORM NEXT-BOOK
                 WHEN S-NO < B-NO
                    PERFORM SHELF-DONE
                    PERFORM NEXT-SHELF
                 WHEN OTHER
                    ADD 1 TO BOOKS-LEFT-OVER
                    DISPLAY 'NO SHELF ' B-NO
                    PERFORM NEXT-BOOK
              END-EVALUATE
           END-PERFORM
           IF SHELVES-USED > 1 AND BOOKS-LEFT-OVER = 0
              DISPLAY 'ALL BOOKS ARE BACK'
           END-IF
           CLOSE SHELF-FILE BOOK-FILE
           STOP RUN.
       PUT-BACK.
           ADD 1 TO ON-THIS-SHELF
           IF S-KIND = 'L'
              DISPLAY 'A LOCKED SHELF'
           ELSE
              EVALUATE B-SIZE
                 WHEN 'S'
                    IF B-WIDTH > S-ROOM
                       DISPLAY 'NO ROOM'
                    ELSE
                       SUBTRACT B-WIDTH FROM S-ROOM
                    END-IF
                 WHEN 'F'
                    MOVE 'L' TO S-KIND
                 WHEN OTHER
                    DISPLAY 'NO SUCH SIZE'
              END-EVALUATE
           END-IF.
       SHELF-DONE.
           IF ON-THIS-SHELF = 0
              ADD 1 TO SHELVES-EMPTY
           ELSE
              ADD 1 TO SHELVES-USED
              IF ON-THIS-SHELF > 2
                 DISPLAY 'A FULL SHELF'
              END-IF
           END-IF
           MOVE 0 TO ON-THIS-SHELF.
       NEXT-SHELF.
           READ SHELF-FILE
              AT END
                 MOVE 9999 TO S-NO
              NOT AT END
                 IF SHELF-NO NOT > LAST-SHELF
                    DISPLAY 'SHELVES OUT OF ORDER'
                    CLOSE SHELF-FILE BOOK-FILE
                    STOP RUN
                 END-IF
                 MOVE SHELF-NO TO S-NO LAST-SHELF
                 MOVE SHELF-ROOM TO S-ROOM
                 MOVE SHELF-KIND TO S-KIND
           END-READ.
       NEXT-BOOK.
           READ BOOK-FILE
              AT END
                 MOVE 9999 TO B-NO
              NOT AT END
                 MOVE BOOK-SHELF TO B-NO
                 MOVE BOOK-SIZE TO B-SIZE
                 MOVE BOOK-WIDTH TO B-WIDTH
           END-READ.

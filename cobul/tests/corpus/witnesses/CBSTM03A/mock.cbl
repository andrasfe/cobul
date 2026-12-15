       IDENTIFICATION DIVISION.
       PROGRAM-ID.    CBSTM03A.
       AUTHOR.        AWS.
      ******************************************************************
      * Program     : CBSTM03A.CBL
      * Application : CardDemo
      * Type        : BATCH COBOL Program
      * Function    : Print Account Statements from Transaction data
      *               in two formats : 1/plain text and 2/HTML
      ******************************************************************
      * Copyright Amazon.com, Inc. or its affiliates.
      * All Rights Reserved.
      *
      * Licensed under the Apache License, Version 2.0 (the "License").
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at
      *
      *    http://www.apache.org/licenses/LICENSE-2.0
      *
      * Unless required by applicable law or agreed to in writing,
      * software distributed under the License is distributed on an
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,
      * either express or implied. See the License for the specific
      * language governing permissions and limitations under the License
      ******************************************************************
      * This program is to create statement based on the data in
      * transaction file. The following features are excercised
      * to help create excercise modernization tooling
      ******************************************************************
      *  1. Mainframe Control block addressing
      *  2. Alter and GO TO statements
      *  3. COMP and COMP-3 variables
      *  4. 2 dimensional array
      *  5. Call to Subroutine
      ******************************************************************
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT MOCK-FILE ASSIGN TO
              'MOCKDATA'
              ORGANIZATION IS LINE SEQUENTIAL
              FILE STATUS IS MOCK-FILE-STATUS.
      *    SELECT STMT-FILE ASSIGN TO STMTFILE.
           SELECT STMT-FILE ASSIGN TO 'STMT-FILE'.
      *    SELECT HTML-FILE ASSIGN TO HTMLFILE.
           SELECT HTML-FILE ASSIGN TO 'HTML-FILE'.
      *
       DATA DIVISION.
       FILE SECTION.
       FD MOCK-FILE.
       01 MOCK-FILE-RECORD     PIC X(80).

       FD  STMT-FILE.
       01  FD-STMTFILE-REC         PIC X(80).
       FD  HTML-FILE.
       01  FD-HTMLFILE-REC         PIC X(100).

       WORKING-STORAGE SECTION.

      * SPECTER MOCK INFRASTRUCTURE
       01 MOCK-RECORD.
           05 MOCK-OP-KEY        PIC X(30).
           05 MOCK-ALPHA-STATUS  PIC X(20).
           05 MOCK-NUM-STATUS    PIC S9(09).
           05 MOCK-FILLER        PIC X(21).
       01 MOCK-PENDING-RECORD.
           05 MOCK-PENDING-OP-KEY       PIC X(30).
           05 MOCK-PENDING-ALPHA-STATUS PIC X(20).
           05 MOCK-PENDING-NUM-STATUS   PIC S9(09).
           05 MOCK-PENDING-FILLER       PIC X(21).
       01 MOCK-PENDING-FLAG     PIC X VALUE 'N'.
       01 MOCK-EOF-FLAG         PIC X VALUE 'N'.
       01 MOCK-FILE-STATUS      PIC XX VALUE '00'.
      * SPECTER: consecutive SQL-FETCH counter for cursor
      *         loop termination (auto-set SQLCODE=100
      *         after threshold to break infinite loops).
       01 SPECTER-FETCH-CTR     PIC 9(04) COMP VALUE 0.

      * SPECTER COMMON STUBS
       01 DIBSTAT               PIC X(02) VALUE SPACES.
       01 SQLCODE               PIC S9(09) COMP VALUE 0.


      * SPECTER: COPY COSTM01 (not found)

      * SPECTER: COPY CVACT03Y (not found)

      * SPECTER: COPY CUSTREC (not found)

      * SPECTER: COPY CVACT01Y (not found)

       01  COMP-VARIABLES          COMP.
           05  CR-CNT              PIC S9(4) VALUE 0.
           05  TR-CNT              PIC S9(4) VALUE 0.
           05  CR-JMP              PIC S9(4) VALUE 0.
           05  TR-JMP              PIC S9(4) VALUE 0.
       01  COMP3-VARIABLES         COMP-3.
           05  WS-TOTAL-AMT        PIC S9(9)V99 VALUE 0.
       01  MISC-VARIABLES.
           05  WS-FL-DD            PIC X(8) VALUE 'TRNXFILE'.
           05  WS-TRN-AMT          PIC S9(9)V99 VALUE 0.
           05  WS-SAVE-CARD VALUE SPACES PIC X(16).
           05  END-OF-FILE         PIC X(01) VALUE 'N'.
       01  WS-M03B-AREA.
           05  WS-M03B-DD          PIC X(08).
           05  WS-M03B-OPER        PIC X(01).
             88  M03B-OPEN       VALUE 'O'.
             88  M03B-CLOSE      VALUE 'C'.
             88  M03B-READ       VALUE 'R'.
             88  M03B-READ-K     VALUE 'K'.
             88  M03B-WRITE      VALUE 'W'.
             88  M03B-REWRITE    VALUE 'Z'.
           05  WS-M03B-RC          PIC X(02).
           05  WS-M03B-KEY         PIC X(25).
           05  WS-M03B-KEY-LN      PIC S9(4).
           05  WS-M03B-FLDT        PIC X(1000).

       01  STATEMENT-LINES.
           05  ST-LINE0.
               10  FILLER  VALUE ALL '*'                PIC X(31).
               10  FILLER  VALUE ALL 'START OF STATEMENT' PIC X(18).
               10  FILLER  VALUE ALL '*'                PIC X(31).
           05  ST-LINE1.
               10  ST-NAME                              PIC X(75).
               10  FILLER  VALUE SPACES                 PIC X(05).
           05  ST-LINE2.
               10  ST-ADD1                              PIC X(50).
               10  FILLER  VALUE SPACES                 PIC X(30).
           05  ST-LINE3.
               10  ST-ADD2                              PIC X(50).
               10  FILLER  VALUE SPACES                 PIC X(30).
           05  ST-LINE4.
               10  ST-ADD3                              PIC X(80).
           05  ST-LINE5.
               10  FILLER  VALUE ALL '-'                PIC X(80).
           05  ST-LINE6.
               10  FILLER  VALUE SPACES                 PIC X(33).
               10  FILLER  VALUE 'Basic Details'        PIC X(14).
               10  FILLER  VALUE SPACES                 PIC X(33).
           05  ST-LINE7.
               10  FILLER  VALUE 'Account ID         :' PIC X(20).
               10  ST-ACCT-ID                           PIC X(20).
               10  FILLER  VALUE SPACES                 PIC X(40).
           05  ST-LINE8.
               10  FILLER  VALUE 'Current Balance    :' PIC X(20).
               10  ST-CURR-BAL                          PIC 9(9).99-.
               10  FILLER  VALUE SPACES                 PIC X(07).
               10  FILLER  VALUE SPACES                 PIC X(40).
           05  ST-LINE9.
               10  FILLER  VALUE 'FICO Score         :' PIC X(20).
               10  ST-FICO-SCORE                        PIC X(20).
               10  FILLER  VALUE SPACES                 PIC X(40).
           05  ST-LINE10.
               10  FILLER  VALUE ALL '-'                PIC X(80).
           05  ST-LINE11.
               10  FILLER  VALUE SPACES                 PIC X(30).
               10  FILLER  VALUE 'TRANSACTION SUMMARY ' PIC X(20).
               10  FILLER  VALUE SPACES                 PIC X(30).
           05  ST-LINE12.
               10  FILLER  VALUE ALL '-'                PIC X(80).
           05  ST-LINE13.
               10  FILLER  VALUE 'Tran ID         '     PIC X(16).
               10  FILLER  VALUE 'Tran Details    '     PIC X(51).
               10  FILLER  VALUE '  Tran Amount'        PIC X(13).
           05  ST-LINE14.
               10  ST-TRANID                            PIC X(16).
               10  FILLER            VALUE ' '          PIC X(01).
               10  ST-TRANDT                            PIC X(49).
               10  FILLER            VALUE '$'          PIC X(01).
               10  ST-TRANAMT                           PIC Z(9).99-.
           05  ST-LINE14A.
               10  FILLER            VALUE 'Total EXP:' PIC X(10).
               10  FILLER            VALUE SPACES       PIC X(56).
               10  FILLER            VALUE '$'          PIC X(01).
               10  ST-TOTAL-TRAMT                       PIC Z(9).99-.
           05  ST-LINE15.
               10  FILLER  VALUE ALL '*'                PIC X(32).
               10  FILLER  VALUE ALL 'END OF STATEMENT' PIC X(16).
               10  FILLER  VALUE ALL '*'                PIC X(32).

       01  HTML-LINES.
           05  HTML-FIXED-LN        PIC X(100).
             88  HTML-L01 VALUE '<!DOCTYPE html>'.
             88  HTML-L02 VALUE '<html lang="en">'.
             88  HTML-L03 VALUE '<head>'.
             88  HTML-L04 VALUE '<meta charset="utf-8">'.
             88  HTML-L05 VALUE '<title>HTML Table Layout</title>'.
             88  HTML-L06 VALUE '</head>'.
             88  HTML-L07 VALUE '<body style="margin:0px;">'.
             88  HTML-L08 VALUE '<table  align="center" frame="box" styl
      -             'e="width:70%; font:12px Segoe UI,sans-serif;">'.
             88  HTML-LTRS VALUE '<tr>'.
             88  HTML-LTRE VALUE '</tr>'.
             88  HTML-LTDS VALUE '<td>'.
             88  HTML-LTDE VALUE '</td>'.
             88  HTML-L10 VALUE '<td colspan="3" style="padding:0px 5px;
      -             'background-color:#1d1d96b3;">'.
             88  HTML-L15 VALUE '<td colspan="3" style="padding:0px 5px;
      -             'background-color:#FFAF33;">'.
             88  HTML-L16
               VALUE '<p style="font-size:16px">Bank of XYZ</p>'.
             88  HTML-L17
               VALUE '<p>410 Terry Ave N</p>'.
             88  HTML-L18
               VALUE '<p>Seattle WA 99999</p>'.
             88  HTML-L22-35
                          VALUE '<td colspan="3" style="padding:0px 5px;
      -              'background-color:#f2f2f2;">'.
             88  HTML-L30-42
                          VALUE '<td colspan="3" style="padding:0px 5px;
      -              'background-color:#33FFD1; text-align:center;">'.
             88  HTML-L31
               VALUE '<p style="font-size:16px">Basic Details</p>'.
             88  HTML-L43
              VALUE '<p style="font-size:16px">Transaction Summary</p>'.
             88  HTML-L47
               VALUE '<td style="width:25%; padding:0px 5px; background-
      -              'color:#33FF5E; text-align:left;">'.
             88  HTML-L48
               VALUE '<p style="font-size:16px">Tran ID</p>'.
             88  HTML-L50
               VALUE '<td style="width:55%; padding:0px 5px; background-
      -              'color:#33FF5E; text-align:left;">'.
             88  HTML-L51
               VALUE '<p style="font-size:16px">Tran Details</p>'.
             88  HTML-L53
               VALUE '<td style="width:20%; padding:0px 5px; background-
      -              'color:#33FF5E; text-align:right;">'.
             88  HTML-L54
               VALUE '<p style="font-size:16px">Amount</p>'.
             88  HTML-L58
               VALUE '<td style="width:25%; padding:0px 5px; background-
      -              'color:#f2f2f2; text-align:left;">'.
             88  HTML-L61
               VALUE '<td style="width:55%; padding:0px 5px; background-
      -              'color:#f2f2f2; text-align:left;">'.
             88  HTML-L64
               VALUE '<td style="width:20%; padding:0px 5px; background-
      -              'color:#f2f2f2; text-align:right;">'.
             88  HTML-L75
               VALUE '<h3>End of Statement</h3>'.
             88  HTML-L78 VALUE '</table>'.
             88  HTML-L79 VALUE '</body>'.
             88  HTML-L80 VALUE '</html>'.
           05  HTML-L11.
               10  FILLER   PIC X(34)
                          VALUE '<h3>Statement for Account Number: '.
               10  L11-ACCT PIC X(20).
               10  FILLER   PIC X(05) VALUE '</h3>'.
           05  HTML-L23.
               10  FILLER   PIC X(26)
                          VALUE '<p style="font-size:16px">'.
               10  L23-NAME PIC X(50).
           05  HTML-ADDR-LN PIC X(100).
           05  HTML-BSIC-LN PIC X(100).
           05  HTML-TRAN-LN PIC X(100).

       01  WS-TRNX-TABLE.
           05  WS-CARD-TBL OCCURS 51 TIMES.
               10  WS-CARD-NUM                          PIC X(16).
               10  WS-TRAN-TBL OCCURS 10 TIMES.
                   15  WS-TRAN-NUM                      PIC X(16).
                   15  WS-TRAN-REST                     PIC X(318).
       01  WS-TRN-TBL-CNTR.
           05  WS-TRN-TBL-CTR OCCURS 51 TIMES.
               10  WS-TRCT               PIC S9(4) COMP.

       01  PSAPTR                  POINTER.
       01  BUMP-TIOT               PIC S9(08) BINARY VALUE ZERO.
       01  TIOT-INDEX              REDEFINES BUMP-TIOT POINTER.

       01  XREF-ACCT-ID.
           05  FILLER PIC X.
       01  XREF-CUST-ID.
           05  FILLER PIC X.
       01  ACCOUNT-RECORD PIC X(256).
       01  ACCT-CURR-BAL PIC S9(13)V99 COMP-3.
       01  ACCT-ID PIC X(20).
       01  CARD-XREF-RECORD PIC X(256).
       01  CUST-ADDR-COUNTRY-CD PIC X(02).
       01  CUST-ADDR-LINE-1 PIC X(256).
       01  CUST-ADDR-LINE-2 PIC X(256).
       01  CUST-ADDR-LINE-3 PIC X(256).
       01  CUST-ADDR-STATE-CD PIC X(02).
       01  CUST-ADDR-ZIP PIC X(256).
       01  CUST-FICO-CREDIT-SCORE PIC X(256).
       01  CUST-FIRST-NAME PIC X(256).
       01  CUST-LAST-NAME PIC X(256).
       01  CUST-MIDDLE-NAME PIC X(20).
       01  CUSTOMER-RECORD PIC X(256).
       01  TRNX-AMT PIC S9(13)V99 COMP-3.
       01  TRNX-CARD-NUM PIC X(20).
       01  TRNX-DESC PIC X(256).
       01  TRNX-ID PIC X(20).
       01  TRNX-RECORD PIC X(256).
       01  TRNX-REST PIC X(256).
       01  XREF-CARD-NUM PIC X(20).
       01  ALIGN-PSA        PIC 9(16) BINARY.
       01  PSA-BLOCK.
           05  FILLER       PIC X(536).
           05  TCB-POINT    POINTER.
       01  TCB-BLOCK.
           05  FILLER       PIC X(12).
           05  TIOT-POINT   POINTER.
       01  TIOT-BLOCK.
           05  TIOTNJOB     PIC X(08).
           05  TIOTJSTP     PIC X(08).
           05  TIOTPSTP     PIC X(08).
       01  TIOT-ENTRY.
           05  TIOT-SEG.
               10  TIO-LEN  PIC X(01).
               10  FILLER   PIC X(03).
               10  TIOCDDNM PIC X(08).
               10  FILLER   PIC X(05).
               10  UCB-ADDR PIC X(03).
                   88 NULL-UCB    VALUES LOW-VALUES.
           05  FILLER       PIC X(04).
             88  END-OF-TIOT      VALUE LOW-VALUES.
      *LINKAGE SECTION.
      *01  ALIGN-PSA        PIC 9(16) BINARY.
      *01  PSA-BLOCK.
      *    05  FILLER       PIC X(536).
      *    05  TCB-POINT    POINTER.
      *01  TCB-BLOCK.
      *    05  FILLER       PIC X(12).
      *    05  TIOT-POINT   POINTER.
      *01  TIOT-BLOCK.
      *    05  TIOTNJOB     PIC X(08).
      *    05  TIOTJSTP     PIC X(08).
      *    05  TIOTPSTP     PIC X(08).
      *01  TIOT-ENTRY.
      *    05  TIOT-SEG.
      *        10  TIO-LEN  PIC X(01).
      *        10  FILLER   PIC X(03).
      *        10  TIOCDDNM PIC X(08).
      *        10  FILLER   PIC X(05).
      *        10  UCB-ADDR PIC X(03).
      *            88 NULL-UCB    VALUES LOW-VALUES.
      *    05  FILLER       PIC X(04).
      *      88  END-OF-TIOT      VALUE LOW-VALUES.
      *****************************************************************
       01  WS-ACCT-CASH-LIMIT PIC X(20).
       01  WS-ACCT-CREDIT-LIMIT PIC X(20).
       01  WS-ACCT-CURR-BAL PIC S9(13)V99 COMP-3.
       01  WS-ACCT-CYCLE-CREDIT-AMT PIC S9(13)V99 COMP-3.
       01  WS-ACCT-CYCLE-DEBIT-AMT PIC S9(13)V99 COMP-3.
       01  WS-CUST-ADDR-LINE-1 PIC X(256).
       01  WS-CUST-NAME PIC X(256).
       01  WS-M03B-ACCT-ID PIC X(20).
       01  WS-M03B-CUST-ID PIC X(20).
       01  WS-M03B-RECORD PIC X(256).
       PROCEDURE DIVISION.
           OPEN INPUT MOCK-FILE.
           PERFORM SPECTER-READ-INIT-VARS.
      *****************************************************************
      *    Check Unit Control blocks                                  *
      *****************************************************************
      *> SPECTER (no-op after ALLOCATE prologue): SET ADDRESS OF PSA-BLOCK   TO PSAPTR.
      *> SPECTER (no-op after ALLOCATE prologue): SET ADDRESS OF TCB-BLOCK   TO TCB-POINT.
      *> SPECTER (no-op after ALLOCATE prologue): SET ADDRESS OF TIOT-BLOCK  TO TIOT-POINT.
           SET TIOT-INDEX             TO TIOT-POINT.
           DISPLAY 'Running JCL : ' TIOTNJOB ' Step ' TIOTJSTP.

           COMPUTE BUMP-TIOT = BUMP-TIOT + LENGTH OF TIOT-BLOCK.
      *> SPECTER (no-op after ALLOCATE prologue): SET ADDRESS OF TIOT-ENTRY  TO TIOT-INDEX.

      *> SPECTER: force TIOT-walk exit (LINKAGE walk is OS-level, not exercised)
           MOVE LOW-VALUES TO TIO-LEN.
           DISPLAY 'DD Names from TIOT: '.
           PERFORM UNTIL END-OF-TIOT
                      OR TIO-LEN = LOW-VALUES
               IF NOT NULL-UCB
           DISPLAY '@@B:1:T'
                   DISPLAY ': ' TIOCDDNM ' -- valid UCB'
               ELSE
           DISPLAY '@@B:1:F'
                   DISPLAY ': ' TIOCDDNM ' --  null UCB'
               END-IF
               COMPUTE BUMP-TIOT = BUMP-TIOT + LENGTH OF TIOT-SEG
      *> SPECTER (no-op after ALLOCATE prologue): SET ADDRESS OF TIOT-ENTRY TO TIOT-INDEX
           END-PERFORM.

           IF NOT NULL-UCB
           DISPLAY '@@B:2:T'
               DISPLAY ': ' TIOCDDNM ' -- valid UCB'
           ELSE
           DISPLAY '@@B:2:F'
               DISPLAY ': ' TIOCDDNM ' -- null  UCB'
           END-IF.

      *    OPEN OUTPUT STMT-FILE HTML-FILE.
           DISPLAY 'SPECTER-MOCK:OPEN:STMT-FILE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:3:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:3:F'
           END-IF
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           INITIALIZE WS-TRNX-TABLE WS-TRN-TBL-CNTR.

       0000-START.
           DISPLAY 'SPECTER-TRACE:0000-START'.

           EVALUATE WS-FL-DD
             WHEN 'TRNXFILE'
               ALTER 8100-FILE-OPEN TO PROCEED TO 8100-TRNXFILE-OPEN
           DISPLAY '@@B:4:W1'
               GO TO 8100-FILE-OPEN
             WHEN 'XREFFILE'
               ALTER 8100-FILE-OPEN TO PROCEED TO 8200-XREFFILE-OPEN
           DISPLAY '@@B:4:W2'
               GO TO 8100-FILE-OPEN
             WHEN 'CUSTFILE'
               ALTER 8100-FILE-OPEN TO PROCEED TO 8300-CUSTFILE-OPEN
           DISPLAY '@@B:4:W3'
               GO TO 8100-FILE-OPEN
             WHEN 'ACCTFILE'
               ALTER 8100-FILE-OPEN TO PROCEED TO 8400-ACCTFILE-OPEN
           DISPLAY '@@B:4:W4'
               GO TO 8100-FILE-OPEN
             WHEN 'READTRNX'
           DISPLAY '@@B:4:W5'
               GO TO 8500-READTRNX-READ
             WHEN OTHER
           DISPLAY '@@B:4:WO'
               GO TO 9999-GOBACK.

       1000-MAINLINE.
           DISPLAY 'SPECTER-TRACE:1000-MAINLINE'.
           PERFORM UNTIL END-OF-FILE = 'Y'
               IF  END-OF-FILE = 'N'
           DISPLAY '@@B:5:T'
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=1000-XREFFILE-G'
                   PERFORM 1000-XREFFILE-GET-NEXT
                   IF  END-OF-FILE = 'N'
           DISPLAY '@@B:6:T'
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=2000-CUSTFILE-G'
                       PERFORM 2000-CUSTFILE-GET
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=3000-ACCTFILE-G'
                       PERFORM 3000-ACCTFILE-GET
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=5000-CREATE-STA'
                       PERFORM 5000-CREATE-STATEMENT
                       MOVE 1 TO CR-JMP
                       MOVE ZERO TO WS-TOTAL-AMT
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=4000-TRNXFILE-G'
                       PERFORM 4000-TRNXFILE-GET
           ELSE
           DISPLAY '@@B:6:F'
                   END-IF
           ELSE
           DISPLAY '@@B:5:F'
               END-IF
           END-PERFORM.

           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=9100-TRNXFILE-C'
           PERFORM 9100-TRNXFILE-CLOSE.

           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=9200-XREFFILE-C'
           PERFORM 9200-XREFFILE-CLOSE.

           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=9300-CUSTFILE-C'
           PERFORM 9300-CUSTFILE-CLOSE.

           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=9400-ACCTFILE-C'
           PERFORM 9400-ACCTFILE-CLOSE.

      *    CLOSE STMT-FILE HTML-FILE.
           DISPLAY 'SPECTER-MOCK:CLOSE:STMT-FILE'
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=SPECTER-NEXT-MO'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:7:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:7:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1000-MAINLINE:TO=SPECTER-APPLY-M'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

       9999-GOBACK.
           DISPLAY 'SPECTER-TRACE:9999-GOBACK'.
           CLOSE MOCK-FILE
           GOBACK.

      *---------------------------------------------------------------*
       1000-XREFFILE-GET-NEXT.
           DISPLAY 'SPECTER-TRACE:1000-XREFFILE-GET-NEXT'.

           MOVE 'XREFFILE' TO WS-M03B-DD.
           SET M03B-READ TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
           MOVE SPACES TO WS-M03B-FLDT.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=1000-XREFFILE-GET-NEXT:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:8:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:8:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1000-XREFFILE-GET-NEXT:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           EVALUATE WS-M03B-RC
             WHEN '00'
           DISPLAY '@@B:9:W1'
               CONTINUE
             WHEN '10'
           DISPLAY '@@B:9:W2'
               MOVE 'Y' TO END-OF-FILE
             WHEN OTHER
           DISPLAY '@@B:9:WO'
               DISPLAY 'ERROR READING XREFFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=1000-XREFFILE-GET-NEXT:TO=9999-A'
               PERFORM 9999-ABEND-PROGRAM
           END-EVALUATE.

           MOVE WS-M03B-FLDT TO CARD-XREF-RECORD.

           EXIT.

       2000-CUSTFILE-GET.
           DISPLAY 'SPECTER-TRACE:2000-CUSTFILE-GET'.

           MOVE 'CUSTFILE' TO WS-M03B-DD.
           SET M03B-READ-K TO TRUE.
           MOVE XREF-CUST-ID TO WS-M03B-KEY.
           MOVE ZERO TO WS-M03B-KEY-LN.
           COMPUTE WS-M03B-KEY-LN = LENGTH OF XREF-CUST-ID.
           MOVE ZERO TO WS-M03B-RC.
           MOVE SPACES TO WS-M03B-FLDT.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=2000-CUSTFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:10:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:10:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=2000-CUSTFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           EVALUATE WS-M03B-RC
             WHEN '00'
           DISPLAY '@@B:11:W1'
               CONTINUE
             WHEN OTHER
           DISPLAY '@@B:11:WO'
               DISPLAY 'ERROR READING CUSTFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=2000-CUSTFILE-GET:TO=9999-ABEND-'
               PERFORM 9999-ABEND-PROGRAM
           END-EVALUATE.

           MOVE WS-M03B-FLDT TO CUSTOMER-RECORD.

           EXIT.

       3000-ACCTFILE-GET.
           DISPLAY 'SPECTER-TRACE:3000-ACCTFILE-GET'.

           MOVE 'ACCTFILE' TO WS-M03B-DD.
           SET M03B-READ-K TO TRUE.
           MOVE XREF-ACCT-ID TO WS-M03B-KEY.
           MOVE ZERO TO WS-M03B-KEY-LN.
           COMPUTE WS-M03B-KEY-LN = LENGTH OF XREF-ACCT-ID.
           MOVE ZERO TO WS-M03B-RC.
           MOVE SPACES TO WS-M03B-FLDT.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=3000-ACCTFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:12:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:12:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=3000-ACCTFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           EVALUATE WS-M03B-RC
             WHEN '00'
           DISPLAY '@@B:13:W1'
               CONTINUE
             WHEN OTHER
           DISPLAY '@@B:13:WO'
               DISPLAY 'ERROR READING ACCTFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=3000-ACCTFILE-GET:TO=9999-ABEND-'
               PERFORM 9999-ABEND-PROGRAM
           END-EVALUATE.

           MOVE WS-M03B-FLDT TO ACCOUNT-RECORD.

           EXIT.

       4000-TRNXFILE-GET.
           DISPLAY 'SPECTER-TRACE:4000-TRNXFILE-GET'.
           PERFORM VARYING CR-JMP FROM 1 BY 1
             UNTIL CR-JMP > CR-CNT
             OR (WS-CARD-NUM (CR-JMP) > XREF-CARD-NUM)
               IF XREF-CARD-NUM = WS-CARD-NUM (CR-JMP)
           DISPLAY '@@B:14:T'
                   MOVE WS-CARD-NUM (CR-JMP) TO TRNX-CARD-NUM
                   PERFORM VARYING TR-JMP FROM 1 BY 1
                     UNTIL (TR-JMP > WS-TRCT (CR-JMP))
                       MOVE WS-TRAN-NUM (CR-JMP, TR-JMP)
                         TO TRNX-ID
                       MOVE WS-TRAN-REST (CR-JMP, TR-JMP)
                         TO TRNX-REST
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=6000-WRITE-'
                       PERFORM 6000-WRITE-TRANS
                       ADD TRNX-AMT TO WS-TOTAL-AMT
                   END-PERFORM
           ELSE
           DISPLAY '@@B:14:F'
               END-IF
           END-PERFORM.
           MOVE WS-TOTAL-AMT TO WS-TRN-AMT.
           MOVE WS-TRN-AMT TO ST-TOTAL-TRAMT.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE12.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:15:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:15:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE14A.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:16:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:16:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE15.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:17:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:17:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:18:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:18:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L10 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:19:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:19:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L75 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:20:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:20:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:21:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:21:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:22:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:22:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L78 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:23:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:23:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L79 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:24:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:24:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L80 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:25:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:25:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=4000-TRNXFILE-GET:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           EXIT.
      *---------------------------------------------------------------*
       5000-CREATE-STATEMENT.
           DISPLAY 'SPECTER-TRACE:5000-CREATE-STATEMENT'.
           INITIALIZE STATEMENT-LINES.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE0.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:26:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:26:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=5100-WR'
           PERFORM 5100-WRITE-HTML-HEADER THRU 5100-EXIT.
           STRING CUST-FIRST-NAME DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  CUST-MIDDLE-NAME DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  CUST-LAST-NAME DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  INTO ST-NAME
           END-STRING.
           MOVE CUST-ADDR-LINE-1 TO ST-ADD1.
           MOVE CUST-ADDR-LINE-2 TO ST-ADD2.
           STRING CUST-ADDR-LINE-3 DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  CUST-ADDR-STATE-CD DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  CUST-ADDR-COUNTRY-CD DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  CUST-ADDR-ZIP DELIMITED BY ' '
                  ' ' DELIMITED BY SIZE
                  INTO ST-ADD3
           END-STRING.

           MOVE ACCT-ID TO ST-ACCT-ID.
           MOVE ACCT-CURR-BAL TO ST-CURR-BAL.
           MOVE CUST-FICO-CREDIT-SCORE TO ST-FICO-SCORE.
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=5200-WR'
           PERFORM 5200-WRITE-HTML-NMADBS THRU 5200-EXIT.

      *    WRITE FD-STMTFILE-REC FROM ST-LINE1.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:27:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:27:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE2.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:28:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:28:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE3.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:29:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:29:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE4.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:30:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:30:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE5.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:31:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:31:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE6.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:32:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:32:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE5.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:33:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:33:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE7.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:34:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:34:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE8.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:35:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:35:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE9.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:36:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:36:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE10.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:37:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:37:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE11.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:38:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:38:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE12.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:39:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:39:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE13.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:40:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:40:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE12.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:41:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:41:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5000-CREATE-STATEMENT:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           EXIT.

       5100-WRITE-HTML-HEADER.
           DISPLAY 'SPECTER-TRACE:5100-WRITE-HTML-HEADER'.

           SET HTML-L01 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:42:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:42:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L02 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:43:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:43:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L03 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:44:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:44:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L04 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:45:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:45:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L05 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:46:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:46:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L06 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:47:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:47:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L07 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:48:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:48:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L08 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:49:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:49:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:50:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:50:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L10 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:51:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:51:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           MOVE ACCT-ID TO L11-ACCT.
      *    WRITE FD-HTMLFILE-REC FROM HTML-L11.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:52:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:52:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:53:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:53:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:54:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:54:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:55:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:55:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L15 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:56:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:56:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L16 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:57:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:57:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L17 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:58:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:58:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L18 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:59:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:59:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:60:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:60:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:61:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:61:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:62:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:62:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L22-35 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:63:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:63:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5100-WRITE-HTML-HEADER:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

       5100-EXIT.
           DISPLAY 'SPECTER-TRACE:5100-EXIT'.
           EXIT.

      *---------------------------------------------------------------*
       5200-WRITE-HTML-NMADBS.
           DISPLAY 'SPECTER-TRACE:5200-WRITE-HTML-NMADBS'.

           MOVE ST-NAME TO L23-NAME.
           MOVE SPACES TO FD-HTMLFILE-REC
           STRING '<p style="font-size:16px">' DELIMITED BY '*'
                  L23-NAME DELIMITED BY '  '
                  '  ' DELIMITED BY SIZE
                  '</p>' DELIMITED BY '*'
                  INTO FD-HTMLFILE-REC
           END-STRING.
      *    WRITE FD-HTMLFILE-REC.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:64:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:64:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-ADDR-LN.
           STRING '<p>' DELIMITED BY '*'
                  ST-ADD1 DELIMITED BY '  '
                  '  ' DELIMITED BY SIZE
                  '</p>' DELIMITED BY '*'
                  INTO HTML-ADDR-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-ADDR-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:65:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:65:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-ADDR-LN.
           STRING '<p>' DELIMITED BY '*'
                  ST-ADD2 DELIMITED BY '  '
                  '  ' DELIMITED BY SIZE
                  '</p>' DELIMITED BY '*'
                  INTO HTML-ADDR-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-ADDR-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:66:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:66:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-ADDR-LN.
           STRING '<p>' DELIMITED BY '*'
                  ST-ADD3 DELIMITED BY '  '
                  '  ' DELIMITED BY SIZE
                  '</p>' DELIMITED BY '*'
                  INTO HTML-ADDR-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-ADDR-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:67:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:67:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:68:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:68:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:69:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:69:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:70:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:70:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L30-42 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:71:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:71:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L31 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:72:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:72:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:73:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:73:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:74:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:74:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:75:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:75:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L22-35 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:76:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:76:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           MOVE SPACES TO HTML-BSIC-LN.
           STRING '<p>Account ID         : ' DELIMITED BY '*'
                  ST-ACCT-ID DELIMITED BY '*'
                  '</p>' DELIMITED BY '*'
                  INTO HTML-BSIC-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-BSIC-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:77:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:77:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-BSIC-LN.
           STRING '<p>Current Balance    : ' DELIMITED BY '*'
                  ST-CURR-BAL DELIMITED BY '*'
                  '</p>' DELIMITED BY '*'
                  INTO HTML-BSIC-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-BSIC-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:78:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:78:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-BSIC-LN.
           STRING '<p>FICO Score         : ' DELIMITED BY '*'
                  ST-FICO-SCORE DELIMITED BY '*'
                  '</p>' DELIMITED BY '*'
                  INTO HTML-BSIC-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-BSIC-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:79:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:79:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:80:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:80:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:81:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:81:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:82:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:82:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L30-42 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:83:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:83:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L43 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:84:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:84:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:85:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:85:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:86:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:86:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:87:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:87:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L47 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:88:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:88:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L48 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:89:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:89:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:90:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:90:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L50 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:91:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:91:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L51 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:92:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:92:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:93:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:93:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L53 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:94:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:94:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-L54 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:95:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:95:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:96:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:96:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:97:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:97:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=5200-WRITE-HTML-NMADBS:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

       5200-EXIT.
           DISPLAY 'SPECTER-TRACE:5200-EXIT'.
           EXIT.

      *---------------------------------------------------------------*
       6000-WRITE-TRANS.
           DISPLAY 'SPECTER-TRACE:6000-WRITE-TRANS'.
           MOVE TRNX-ID TO ST-TRANID.
           MOVE TRNX-DESC TO ST-TRANDT.
           MOVE TRNX-AMT TO ST-TRANAMT.
      *    WRITE FD-STMTFILE-REC FROM ST-LINE14.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-STMTFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:98:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:98:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-LTRS TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:99:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:99:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-L58 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:100:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:100:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-TRAN-LN.
           STRING '<p>' DELIMITED BY '*'
                  ST-TRANID DELIMITED BY '*'
                  '</p>' DELIMITED BY '*'
                  INTO HTML-TRAN-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-TRAN-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:101:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:101:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:102:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:102:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-L61 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:103:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:103:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-TRAN-LN.
           STRING '<p>' DELIMITED BY '*'
                  ST-TRANDT DELIMITED BY '*'
                  '</p>' DELIMITED BY '*'
                  INTO HTML-TRAN-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-TRAN-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:104:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:104:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:105:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:105:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-L64 TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:106:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:106:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           MOVE SPACES TO HTML-TRAN-LN.
           STRING '<p>' DELIMITED BY '*'
                  ST-TRANAMT DELIMITED BY '*'
                  '</p>' DELIMITED BY '*'
                  INTO HTML-TRAN-LN
           END-STRING.
      *    WRITE FD-HTMLFILE-REC FROM HTML-TRAN-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:107:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:107:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           SET HTML-LTDE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:108:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:108:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           SET HTML-LTRE TO TRUE.
      *    WRITE FD-HTMLFILE-REC FROM HTML-FIXED-LN.
           DISPLAY 'SPECTER-MOCK:WRITE:FD-HTMLFILE-REC'
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-NEXT'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:109:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:109:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=6000-WRITE-TRANS:TO=SPECTER-APPL'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           EXIT.

      *---------------------------------------------------------------*
       8100-FILE-OPEN.
           GO TO 8100-TRNXFILE-OPEN
           .

       8100-TRNXFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:8100-TRNXFILE-OPEN'.
           MOVE 'TRNXFILE' TO WS-M03B-DD.
           SET M03B-OPEN TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=8100-TRNXFILE-OPEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:110:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:110:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=8100-TRNXFILE-OPEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:111:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:111:F'
               DISPLAY 'ERROR OPENING TRNXFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=8100-TRNXFILE-OPEN:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           SET M03B-READ TO TRUE.
           MOVE SPACES TO WS-M03B-FLDT.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=8100-TRNXFILE-OPEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:112:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:112:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=8100-TRNXFILE-OPEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:113:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:113:F'
               DISPLAY 'ERROR READING TRNXFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=8100-TRNXFILE-OPEN:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           MOVE WS-M03B-FLDT TO TRNX-RECORD.
           MOVE TRNX-CARD-NUM TO WS-SAVE-CARD.
           MOVE 1 TO CR-CNT.
           MOVE 0 TO TR-CNT.
           MOVE 'READTRNX' TO WS-FL-DD.
           GO TO 0000-START.
           EXIT.

      *---------------------------------------------------------------*
       8200-XREFFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:8200-XREFFILE-OPEN'.
           MOVE 'XREFFILE' TO WS-M03B-DD.
           SET M03B-OPEN TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=8200-XREFFILE-OPEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:114:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:114:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=8200-XREFFILE-OPEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:115:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:115:F'
               DISPLAY 'ERROR OPENING XREFFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=8200-XREFFILE-OPEN:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           MOVE 'CUSTFILE' TO WS-FL-DD.
           GO TO 0000-START.
           EXIT.
      *---------------------------------------------------------------*
       8300-CUSTFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:8300-CUSTFILE-OPEN'.
           MOVE 'CUSTFILE' TO WS-M03B-DD.
           SET M03B-OPEN TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=8300-CUSTFILE-OPEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:116:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:116:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=8300-CUSTFILE-OPEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:117:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:117:F'
               DISPLAY 'ERROR OPENING CUSTFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=8300-CUSTFILE-OPEN:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           MOVE 'ACCTFILE' TO WS-FL-DD.
           GO TO 0000-START.
           EXIT.
      *---------------------------------------------------------------*
       8400-ACCTFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:8400-ACCTFILE-OPEN'.
           MOVE 'ACCTFILE' TO WS-M03B-DD.
           SET M03B-OPEN TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=8400-ACCTFILE-OPEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:118:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:118:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=8400-ACCTFILE-OPEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:119:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:119:F'
               DISPLAY 'ERROR OPENING ACCTFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=8400-ACCTFILE-OPEN:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           GO TO 1000-MAINLINE.
           EXIT.
      *---------------------------------------------------------------*
       8500-READTRNX-READ.
           DISPLAY 'SPECTER-TRACE:8500-READTRNX-READ'.
           IF WS-SAVE-CARD = TRNX-CARD-NUM
           DISPLAY '@@B:120:T'
               ADD 1 TO TR-CNT
           ELSE
           DISPLAY '@@B:120:F'
               MOVE TR-CNT TO WS-TRCT (CR-CNT)
               ADD 1 TO CR-CNT
               MOVE 1 TO TR-CNT
           END-IF.

           MOVE TRNX-CARD-NUM TO WS-CARD-NUM (CR-CNT).
           MOVE TRNX-ID TO WS-TRAN-NUM (CR-CNT, TR-CNT).
           MOVE TRNX-REST TO WS-TRAN-REST (CR-CNT, TR-CNT).
           MOVE TRNX-CARD-NUM TO WS-SAVE-CARD.

           MOVE 'TRNXFILE' TO WS-M03B-DD.
           SET M03B-READ TO TRUE.
           MOVE SPACES TO WS-M03B-FLDT.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=8500-READTRNX-READ:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:121:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:121:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=8500-READTRNX-READ:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           EVALUATE WS-M03B-RC
             WHEN '00'
           DISPLAY '@@B:122:W1'
               MOVE WS-M03B-FLDT TO TRNX-RECORD
               GO TO 8500-READTRNX-READ
             WHEN '10'
           DISPLAY '@@B:122:W2'
               GO TO 8599-EXIT
             WHEN OTHER
           DISPLAY '@@B:122:WO'
               DISPLAY 'ERROR READING TRNXFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=8500-READTRNX-READ:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-EVALUATE.

       8599-EXIT.
           DISPLAY 'SPECTER-TRACE:8599-EXIT'.
           MOVE TR-CNT TO WS-TRCT (CR-CNT).
           MOVE 'XREFFILE' TO WS-FL-DD.
           GO TO 0000-START.
           EXIT.

      *---------------------------------------------------------------*
       9100-TRNXFILE-CLOSE.
           DISPLAY 'SPECTER-TRACE:9100-TRNXFILE-CLOSE'.
           MOVE 'TRNXFILE' TO WS-M03B-DD.
           SET M03B-CLOSE TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=9100-TRNXFILE-CLOSE:TO=SPECTER-N'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:123:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:123:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=9100-TRNXFILE-CLOSE:TO=SPECTER-A'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:124:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:124:F'
               DISPLAY 'ERROR CLOSING TRNXFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=9100-TRNXFILE-CLOSE:TO=9999-ABEN'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           EXIT.

      *---------------------------------------------------------------*
       9200-XREFFILE-CLOSE.
           DISPLAY 'SPECTER-TRACE:9200-XREFFILE-CLOSE'.
           MOVE 'XREFFILE' TO WS-M03B-DD.
           SET M03B-CLOSE TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=9200-XREFFILE-CLOSE:TO=SPECTER-N'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:125:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:125:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=9200-XREFFILE-CLOSE:TO=SPECTER-A'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:126:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:126:F'
               DISPLAY 'ERROR CLOSING XREFFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=9200-XREFFILE-CLOSE:TO=9999-ABEN'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           EXIT.
      *---------------------------------------------------------------*
       9300-CUSTFILE-CLOSE.
           DISPLAY 'SPECTER-TRACE:9300-CUSTFILE-CLOSE'.
           MOVE 'CUSTFILE' TO WS-M03B-DD.
           SET M03B-CLOSE TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=9300-CUSTFILE-CLOSE:TO=SPECTER-N'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:127:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:127:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=9300-CUSTFILE-CLOSE:TO=SPECTER-A'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:128:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:128:F'
               DISPLAY 'ERROR CLOSING CUSTFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=9300-CUSTFILE-CLOSE:TO=9999-ABEN'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           EXIT.
      *---------------------------------------------------------------*
       9400-ACCTFILE-CLOSE.
           DISPLAY 'SPECTER-TRACE:9400-ACCTFILE-CLOSE'.
           MOVE 'ACCTFILE' TO WS-M03B-DD.
           SET M03B-CLOSE TO TRUE.
           MOVE ZERO TO WS-M03B-RC.
      *    CALL 'CBSTM03B' USING WS-M03B-AREA.
           DISPLAY 'SPECTER-MOCK:CALL:CBSTM03B'
           DISPLAY 'SPECTER-CALL:FROM=9400-ACCTFILE-CLOSE:TO=SPECTER-N'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:129:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:129:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=9400-ACCTFILE-CLOSE:TO=SPECTER-A'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           IF WS-M03B-RC = '00' OR '04'
           DISPLAY '@@B:130:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:130:F'
               DISPLAY 'ERROR CLOSING ACCTFILE'
               DISPLAY 'RETURN CODE: ' WS-M03B-RC
           DISPLAY 'SPECTER-CALL:FROM=9400-ACCTFILE-CLOSE:TO=9999-ABEN'
               PERFORM 9999-ABEND-PROGRAM
           END-IF.

           EXIT.

       9999-ABEND-PROGRAM.
           DISPLAY 'SPECTER-TRACE:9999-ABEND-PROGRAM'.
           DISPLAY 'ABENDING PROGRAM'
      *    CALL 'CEE3ABD'.
           DISPLAY 'SPECTER-MOCK:CALL:CEE3ABD'
           DISPLAY 'SPECTER-CALL:FROM=9999-ABEND-PROGRAM:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:131:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:131:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=9999-ABEND-PROGRAM:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.
      * SPECTER: neutralized for coverage
           CONTINUE.

      * SPECTER: exit paragraph for CICS RETURN/XCTL
       SPECTER-EXIT-PARA.
           CLOSE MOCK-FILE
           STOP RUN.

      * SPECTER: read init records from mock file
       SPECTER-READ-INIT-VARS.
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:132:T'
              GO TO SPECTER-INIT-DONE
           ELSE
           DISPLAY '@@B:132:F'
           END-IF
           IF MOCK-OP-KEY(1:5) = 'INIT:'
             EVALUATE MOCK-OP-KEY(6:25)
               WHEN 'WS-FL-DD                 '
           DISPLAY '@@B:133:W1'
                 MOVE MOCK-ALPHA-STATUS TO WS-FL-DD
               WHEN 'END-OF-FILE              '
           DISPLAY '@@B:133:W2'
                 MOVE MOCK-ALPHA-STATUS TO END-OF-FILE
               WHEN 'WS-TRN-TBL-CNTR          '
           DISPLAY '@@B:133:W3'
                 MOVE MOCK-ALPHA-STATUS TO WS-TRN-TBL-CNTR
               WHEN 'WS-TOTAL-AMT             '
           DISPLAY '@@B:133:W4'
                 MOVE MOCK-ALPHA-STATUS TO WS-TOTAL-AMT
               WHEN 'CR-JMP                   '
           DISPLAY '@@B:133:W5'
                 MOVE MOCK-ALPHA-STATUS TO CR-JMP
               WHEN 'WS-M03B-DD               '
           DISPLAY '@@B:133:W6'
                 MOVE MOCK-ALPHA-STATUS TO WS-M03B-DD
               WHEN 'WS-M03B-RC               '
           DISPLAY '@@B:133:W7'
                 MOVE MOCK-ALPHA-STATUS TO WS-M03B-RC
               WHEN 'WS-M03B-FLDT             '
           DISPLAY '@@B:133:W8'
                 MOVE MOCK-ALPHA-STATUS TO WS-M03B-FLDT
               WHEN 'WS-M03B-CUST-ID          '
           DISPLAY '@@B:133:W9'
                 MOVE MOCK-ALPHA-STATUS TO WS-M03B-CUST-ID
               WHEN 'WS-M03B-ACCT-ID          '
           DISPLAY '@@B:133:W10'
                 MOVE MOCK-ALPHA-STATUS TO WS-M03B-ACCT-ID
               WHEN 'WS-M03B-RECORD           '
           DISPLAY '@@B:133:W11'
                 MOVE MOCK-ALPHA-STATUS TO WS-M03B-RECORD
               WHEN 'WS-TRNX-TABLE            '
           DISPLAY '@@B:133:W12'
                 MOVE MOCK-ALPHA-STATUS TO WS-TRNX-TABLE
               WHEN 'WS-CUST-NAME             '
           DISPLAY '@@B:133:W13'
                 MOVE MOCK-ALPHA-STATUS TO WS-CUST-NAME
               WHEN 'WS-CUST-ADDR-LINE-1      '
           DISPLAY '@@B:133:W14'
                 MOVE MOCK-ALPHA-STATUS TO WS-CUST-ADDR-LINE-1
               WHEN 'WS-ACCT-CURR-BAL         '
           DISPLAY '@@B:133:W15'
                 MOVE MOCK-ALPHA-STATUS TO WS-ACCT-CURR-BAL
               WHEN 'WS-ACCT-CYCLE-DEBIT-AMT  '
           DISPLAY '@@B:133:W16'
                 MOVE MOCK-ALPHA-STATUS TO WS-ACCT-CYCLE-DEBIT-AMT
               WHEN 'WS-ACCT-CYCLE-CREDIT-AMT '
           DISPLAY '@@B:133:W17'
                 MOVE MOCK-ALPHA-STATUS TO WS-ACCT-CYCLE-CREDIT-AMT
               WHEN 'WS-ACCT-CREDIT-LIMIT     '
           DISPLAY '@@B:133:W18'
                 MOVE MOCK-ALPHA-STATUS TO WS-ACCT-CREDIT-LIMIT
               WHEN 'WS-ACCT-CASH-LIMIT       '
           DISPLAY '@@B:133:W19'
                 MOVE MOCK-ALPHA-STATUS TO WS-ACCT-CASH-LIMIT
               WHEN 'BUMP-TIOT                '
           DISPLAY '@@B:133:W20'
                 MOVE MOCK-ALPHA-STATUS TO BUMP-TIOT
               WHEN 'TIO-LEN                  '
           DISPLAY '@@B:133:W21'
                 MOVE MOCK-ALPHA-STATUS TO TIO-LEN
               WHEN 'TIOTNJOB                 '
           DISPLAY '@@B:133:W22'
                 MOVE MOCK-ALPHA-STATUS TO TIOTNJOB
               WHEN 'TIOTJSTP                 '
           DISPLAY '@@B:133:W23'
                 MOVE MOCK-ALPHA-STATUS TO TIOTJSTP
               WHEN 'TIOCDDNM                 '
           DISPLAY '@@B:133:W24'
                 MOVE MOCK-ALPHA-STATUS TO TIOCDDNM
               WHEN 'M03B-READ                '
           DISPLAY '@@B:133:W25'
                 IF MOCK-ALPHA-STATUS = 'R'                    SET
           M03B-READ TO TRUE                  END-IF
               WHEN 'M03B-WRITE               '
           DISPLAY '@@B:133:W26'
                 IF MOCK-ALPHA-STATUS = 'W'                    SET
           M03B-WRITE TO TRUE                  END-IF
               WHEN 'M03B-OPEN                '
           DISPLAY '@@B:133:W27'
                 IF MOCK-ALPHA-STATUS = 'O'                    SET
           M03B-OPEN TO TRUE                  END-IF
               WHEN 'M03B-CLOSE               '
           DISPLAY '@@B:133:W28'
                 IF MOCK-ALPHA-STATUS = 'C'                    SET
           M03B-CLOSE TO TRUE                  END-IF
               WHEN 'FD-STMTFILE-REC          '
           DISPLAY '@@B:133:W33'
                 MOVE MOCK-ALPHA-STATUS TO FD-STMTFILE-REC
               WHEN 'FD-HTMLFILE-REC          '
           DISPLAY '@@B:133:W34'
                 MOVE MOCK-ALPHA-STATUS TO FD-HTMLFILE-REC
             END-EVALUATE
             GO TO SPECTER-READ-INIT-VARS
           END-IF.
           MOVE MOCK-RECORD TO MOCK-PENDING-RECORD
           MOVE 'Y' TO MOCK-PENDING-FLAG.
       SPECTER-INIT-DONE.
           CONTINUE.

      * SPECTER: read the next mock record, honoring pending payload data
       SPECTER-NEXT-MOCK-RECORD.
           IF MOCK-PENDING-FLAG = 'Y'
           DISPLAY '@@B:134:T'
             MOVE MOCK-PENDING-RECORD TO MOCK-RECORD
             MOVE 'N' TO MOCK-PENDING-FLAG
             MOVE 'N' TO MOCK-EOF-FLAG
           ELSE
           DISPLAY '@@B:134:F'
             MOVE 'N' TO MOCK-EOF-FLAG
             READ MOCK-FILE INTO MOCK-RECORD
              AT END
                MOVE 'Y' TO MOCK-EOF-FLAG
                MOVE SPACES TO MOCK-OP-KEY
                MOVE SPACES TO MOCK-ALPHA-STATUS
                MOVE 0 TO MOCK-NUM-STATUS
             END-READ
           END-IF
      * SPECTER synthetic EOF: an `EOF:` op key acts as an
      * on-demand EOF trigger so coverage-mode tests can fire
      * `IF MOCK-EOF-FLAG = 'Y'` :T probes at any read site.
      * Stream-position-controlled by the test deck; Java
      * ignores unmatched op keys, so parity holds.
           IF MOCK-OP-KEY(1:4) = 'EOF:'
           DISPLAY '@@B:135:T'
             MOVE 'Y' TO MOCK-EOF-FLAG
             MOVE SPACES TO MOCK-OP-KEY
             MOVE SPACES TO MOCK-ALPHA-STATUS
             MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:135:F'
           END-IF.

      * SPECTER: apply trailing SET:<var> payload records for the current mock op
       SPECTER-APPLY-MOCK-PAYLOAD.
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:136:T'
              GO TO SPECTER-PAYLOAD-DONE
           ELSE
           DISPLAY '@@B:136:F'
           END-IF
           IF MOCK-OP-KEY(1:4) = 'SET:'
           DISPLAY '@@B:137:T'
             EVALUATE MOCK-OP-KEY(5:26)
               WHEN 'FD-STMTFILE-REC           '
           DISPLAY '@@B:138:W1'
                 MOVE MOCK-ALPHA-STATUS TO FD-STMTFILE-REC
               WHEN 'FD-HTMLFILE-REC           '
           DISPLAY '@@B:138:W2'
                 MOVE MOCK-ALPHA-STATUS TO FD-HTMLFILE-REC
               WHEN OTHER
           DISPLAY '@@B:138:WO'
                 CONTINUE
             END-EVALUATE
             GO TO SPECTER-APPLY-MOCK-PAYLOAD
           ELSE
           DISPLAY '@@B:137:F'
           END-IF
           MOVE MOCK-RECORD TO MOCK-PENDING-RECORD
           MOVE 'Y' TO MOCK-PENDING-FLAG.
       SPECTER-PAYLOAD-DONE.
           CONTINUE.
